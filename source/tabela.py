"""M4 - Guardar e ler as linhas de uma tabela nas páginas de dados.

Cada tabela tem uma "fila" de páginas de dados ligadas entre si:

    página 2 -> página 5 -> página 9 -> (fim)

Cada página de dados é assim:

    Cabeçalho (16 bytes): quantidade de linhas (2) | vazio (2) | próxima página (4) | reservado (8)
    Depois, as linhas, uma colada na outra. Cada linha tem tamanho fixo
    (a soma dos tamanhos das colunas).

Como cada coluna é guardada:
    INT      -> 4 bytes (número com sinal, little-endian)
    CHAR(n)  -> n bytes: o texto em UTF-8 e o resto preenchido com zeros
"""

import struct

from .storage import HEADER_SIZE

FORMATO_CABECALHO_DADOS = "<HxxI"      # quantidade de linhas, (2 bytes vazios), próxima página


def serializa_linha(tabela, valores):
    """Transforma os valores de uma linha em bytes (para gravar na página)."""
    dados = b""
    for coluna, valor in zip(tabela.colunas, valores):
        if coluna.tipo == "INT":
            dados += struct.pack("<i", valor)
        else:
            texto = valor.encode("utf-8")
            dados += texto.ljust(coluna.tamanho, b"\0")     # completa com zeros
    return dados


def desserializa_linha(tabela, dados):
    """Faz o caminho contrário: bytes viram uma lista de valores."""
    valores = []
    inicio = 0
    for coluna in tabela.colunas:
        pedaco = dados[inicio:inicio + coluna.tamanho]
        if coluna.tipo == "INT":
            (numero,) = struct.unpack("<i", pedaco)
            valores.append(numero)
        else:
            valores.append(pedaco.rstrip(b"\0").decode("utf-8"))
        inicio += coluna.tamanho
    return valores


def insere_linha(cache, tabela, valores):
    """Coloca uma linha no fim da tabela (cria uma página nova se a última estiver cheia)."""
    tamanho = tabela.tamanho_registro

    # Anda pela fila de páginas até chegar na última
    numero = tabela.primeira_pagina
    pagina = cache.get_page(numero)
    quantidade, proxima = struct.unpack_from(FORMATO_CABECALHO_DADOS, pagina, 0)
    while proxima != 0:
        numero = proxima
        pagina = cache.get_page(numero)
        quantidade, proxima = struct.unpack_from(FORMATO_CABECALHO_DADOS, pagina, 0)

    # Se a última página está cheia, cria uma nova e liga ela no fim da fila
    if quantidade >= tabela.registros_por_pagina:
        nova = cache.nova_pagina()
        struct.pack_into(FORMATO_CABECALHO_DADOS, pagina, 0, quantidade, nova)
        cache.mark_dirty(numero)

        numero = nova
        pagina = cache.get_page(numero)
        quantidade = 0

    # Grava a linha logo depois das que já existem
    inicio = HEADER_SIZE + quantidade * tamanho
    pagina[inicio:inicio + tamanho] = serializa_linha(tabela, valores)
    struct.pack_into("<H", pagina, 0, quantidade + 1)      # agora tem uma linha a mais
    cache.mark_dirty(numero)


def le_linhas(cache, tabela):
    """Devolve todas as linhas da tabela (lista de listas), na ordem em que foram inseridas."""
    tamanho = tabela.tamanho_registro
    linhas = []

    numero = tabela.primeira_pagina
    while numero != 0:
        pagina = cache.get_page(numero)
        quantidade, proxima = struct.unpack_from(FORMATO_CABECALHO_DADOS, pagina, 0)

        for i in range(quantidade):
            inicio = HEADER_SIZE + i * tamanho
            linhas.append(desserializa_linha(tabela, bytes(pagina[inicio:inicio + tamanho])))

        numero = proxima

    return linhas
