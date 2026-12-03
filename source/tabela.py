"""M4 - Guardar e ler as linhas de uma tabela nas páginas de dados.

Cada tabela tem uma "fila" de páginas de dados ligadas entre si:

    página 2 -> página 5 -> página 9 -> (fim)

Cada página de dados é assim:

    Cabeçalho (16 bytes): slots usados (2) | slots apagados (2) | próxima página (4) | reservado (8)
    Depois, os SLOTS, um colado no outro. Cada slot guarda uma linha e tem tamanho fixo
    (1 byte de "linha ativa" + a soma dos tamanhos das colunas).

Como cada slot é guardado:
    ativa    -> 1 byte: 1 = tem uma linha aqui, 0 = linha apagada (slot livre para reaproveitar)
    INT      -> 4 bytes (número com sinal, little-endian)
    CHAR(n)  -> n bytes: o texto em UTF-8 e o resto preenchido com zeros

Uma linha é identificada por (número da página, número do slot).
Apagar uma linha só zera o slot; o índice (árvore B+) deixa de apontar para ele.
"""

import struct

from .storage import HEADER_SIZE

FORMATO_CABECALHO_DADOS = "<HHI"      # slots usados, slots apagados, próxima página

DESLOCAMENTO_INT = 2 ** 31            # ver chave_do_indice


def chave_do_indice(valor):
    """Transforma um INT (que pode ser negativo) na chave sem sinal da árvore B+.

    Somar 2^31 mantém a ordem: -5 continua menor que 0, que continua menor que 7.
    """
    return valor + DESLOCAMENTO_INT


def serializa_linha(tabela, valores):
    """Transforma os valores de uma linha em bytes (para gravar no slot)."""
    dados = b"\x01"                          # linha ativa
    for coluna, valor in zip(tabela.colunas, valores):
        if coluna.tipo == "INT":
            dados += struct.pack("<i", valor)
        else:
            texto = valor.encode("utf-8")
            dados += texto.ljust(coluna.tamanho, b"\0")     # completa com zeros
    return dados


def desserializa_linha(tabela, dados):
    """Faz o caminho contrário: bytes de um slot viram uma lista de valores."""
    valores = []
    inicio = 1                               # pula o byte de "linha ativa"
    for coluna in tabela.colunas:
        pedaco = dados[inicio:inicio + coluna.tamanho]
        if coluna.tipo == "INT":
            (numero,) = struct.unpack("<i", pedaco)
            valores.append(numero)
        else:
            valores.append(pedaco.rstrip(b"\0").decode("utf-8"))
        inicio += coluna.tamanho
    return valores


def _inicio_do_slot(tabela, slot):
    return HEADER_SIZE + slot * tabela.tamanho_registro


def insere_linha(cache, tabela, valores):
    """Guarda uma linha e devolve (página, slot) onde ela ficou.

    Primeiro procura um slot apagado para reaproveitar. Se não tem nenhum,
    coloca no fim da última página (e cria uma página nova se ela estiver cheia).
    """
    tamanho = tabela.tamanho_registro
    linha = serializa_linha(tabela, valores)

    # Anda pela fila de páginas procurando um slot apagado
    numero = tabela.primeira_pagina
    ultima = numero
    while numero != 0:
        pagina = cache.get_page(numero)
        usados, apagados, proxima = struct.unpack_from(FORMATO_CABECALHO_DADOS, pagina, 0)

        if apagados > 0:
            for slot in range(usados):
                inicio = _inicio_do_slot(tabela, slot)
                if pagina[inicio] == 0:                    # slot apagado: usa ele
                    pagina[inicio:inicio + tamanho] = linha
                    struct.pack_into("<H", pagina, 2, apagados - 1)
                    cache.mark_dirty(numero)
                    return numero, slot

        ultima = numero
        numero = proxima

    # Nenhum slot apagado: coloca no fim da última página
    pagina = cache.get_page(ultima)
    usados, apagados, proxima = struct.unpack_from(FORMATO_CABECALHO_DADOS, pagina, 0)

    # Se a última página está cheia, cria uma nova e liga ela no fim da fila
    if usados >= tabela.registros_por_pagina:
        nova = cache.nova_pagina()
        struct.pack_into("<I", pagina, 4, nova)
        cache.mark_dirty(ultima)

        ultima = nova
        pagina = cache.get_page(ultima)
        usados = 0

    inicio = _inicio_do_slot(tabela, usados)
    pagina[inicio:inicio + tamanho] = linha
    struct.pack_into("<H", pagina, 0, usados + 1)           # agora tem um slot a mais em uso
    cache.mark_dirty(ultima)
    return ultima, usados


def le_linha(cache, tabela, numero_pagina, slot):
    """Lê a linha de (página, slot). Devolve None se o slot está apagado ou não existe."""
    pagina = cache.get_page(numero_pagina)
    usados = struct.unpack_from("<H", pagina, 0)[0]
    if slot < 0 or slot >= usados:
        return None

    inicio = _inicio_do_slot(tabela, slot)
    if pagina[inicio] == 0:
        return None
    return desserializa_linha(tabela, bytes(pagina[inicio:inicio + tabela.tamanho_registro]))


def le_linhas_com_posicao(cache, tabela):
    """Devolve todas as linhas ativas como (página, slot, valores), na ordem em que estão nas páginas."""
    tamanho = tabela.tamanho_registro
    linhas = []

    numero = tabela.primeira_pagina
    while numero != 0:
        pagina = cache.get_page(numero)
        usados, apagados, proxima = struct.unpack_from(FORMATO_CABECALHO_DADOS, pagina, 0)

        for slot in range(usados):
            inicio = _inicio_do_slot(tabela, slot)
            if pagina[inicio] == 1:                          # pula os slots apagados
                valores = desserializa_linha(tabela, bytes(pagina[inicio:inicio + tamanho]))
                linhas.append((numero, slot, valores))

        numero = proxima

    return linhas


def le_linhas(cache, tabela):
    """Devolve só os valores de todas as linhas ativas (lista de listas)."""
    return [valores for _, _, valores in le_linhas_com_posicao(cache, tabela)]


def atualiza_linha(cache, tabela, numero_pagina, slot, valores):
    """Troca os valores da linha que está em (página, slot). A linha continua no mesmo lugar."""
    pagina = cache.get_page(numero_pagina)
    inicio = _inicio_do_slot(tabela, slot)
    pagina[inicio:inicio + tabela.tamanho_registro] = serializa_linha(tabela, valores)
    cache.mark_dirty(numero_pagina)


def remove_linha(cache, tabela, numero_pagina, slot):
    """Apaga a linha de (página, slot): zera o slot e conta mais um slot apagado na página."""
    pagina = cache.get_page(numero_pagina)
    tamanho = tabela.tamanho_registro
    inicio = _inicio_do_slot(tabela, slot)

    pagina[inicio:inicio + tamanho] = bytes(tamanho)       # o primeiro byte vira 0: "linha apagada"
    apagados = struct.unpack_from("<H", pagina, 2)[0]
    struct.pack_into("<H", pagina, 2, apagados + 1)
    cache.mark_dirty(numero_pagina)