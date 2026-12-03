"""MiniDB - demonstração dos módulos M1, M2, M3 e M4 e da remoção/atualização.

Para rodar:   python demo.py

O código do banco fica na pasta source/:
- source/storage.py -> M1: páginas e arquivo em disco
- source/cache.py   -> M2: cache de páginas (Buffer Pool)
- source/btree.py   -> M3: índice em Árvore B+
- source/executor.py e outros -> M4: SQL (tokenizador, parser, catálogo)

(O programa de comandos SQL é o minidb.py; este arquivo é só a demonstração.)
"""

import os
import random

from source import (
    PAGE_SIZE,
    HEADER_SIZE,
    RECORD_SIZE,
    SLOTS_POR_PAGINA,
    DiskStorage,
    BufferPool,
    BPlusTree,
    calcula_deslocamento,
    grava_registro_slot,
    le_registro_slot,
    MiniDB,
    tokeniza,
    parseia,
)
from source.tabela import DESLOCAMENTO_INT


def mostra_hexadecimal(caminho, inicio=8192, quantidade=32):
    """Mostra os bytes do arquivo em hexadecimal (como um editor hex faria)."""
    print(f"\n--- Bytes de {caminho} (do byte {inicio} ao {inicio + quantidade}) ---")
    with open(caminho, "rb") as arquivo:
        arquivo.seek(inicio)
        dados = arquivo.read(quantidade)

    # Mostra 16 bytes por linha
    for i in range(0, len(dados), 16):
        linha = dados[i:i + 16]
        hexa = " ".join(f"{b:02x}" for b in linha)
        texto = "".join(chr(b) if 32 <= b < 127 else "." for b in linha)
        print(f"{inicio + i:08x}  {hexa:<48}  |{texto}|")


def demonstracao_m1():
    print("=" * 60)
    print("M1 - Armazenamento em disco (páginas)")
    print("=" * 60)

    caminho = os.path.join("data", "minidb_demo_m1.db")
    if os.path.exists(caminho):
        os.remove(caminho)          # começa sempre do zero

    print(f"1. Criando o arquivo '{caminho}'...")
    disco = DiskStorage(caminho)
    print(f"   Páginas no começo: {disco.n_paginas}")

    print("   Criando páginas até chegar na página 2...")
    while disco.n_paginas <= 2:
        numero = disco.aloca()
        print(f"   -> Página {numero} criada (4096 bytes zerados)")

    id_aluno = 42
    matricula = 2026100
    print(f"\n2. Gravando no slot 0 da página 2: id={id_aluno}, matrícula={matricula}")
    grava_registro_slot(disco, 2, 0, id_aluno, matricula)

    offset = calcula_deslocamento(2, 0)
    print(f"   Posição no arquivo: 2 * {PAGE_SIZE} + {HEADER_SIZE} + 0 * {RECORD_SIZE} = {offset}")

    print("\n3. Fechando e abrindo o arquivo de novo (como se o programa reiniciasse)...")
    disco.fecha()
    disco = DiskStorage(caminho)

    id_lido, matricula_lida = le_registro_slot(disco, 2, 0)
    print(f"   Lido do disco: id={id_lido}, matrícula={matricula_lida}")

    if id_lido == id_aluno and matricula_lida == matricula:
        print("   [OK] Os dados continuaram no arquivo!")
    else:
        print("   [ERRO] Os dados lidos são diferentes dos gravados!")

    mostra_hexadecimal(caminho)
    disco.fecha()


def demonstracao_m2():
    print("\n" + "=" * 60)
    print("M2 - Cache de páginas (Buffer Pool com LRU)")
    print("=" * 60)

    caminho = os.path.join("data", "minidb_demo_m2.db")
    if os.path.exists(caminho):
        os.remove(caminho)

    disco = DiskStorage(caminho)
    for _ in range(3):
        disco.aloca()               # 3 páginas: 0, 1 e 2

    print("1. Criando um cache que guarda no máximo 2 páginas")
    cache = BufferPool(disco, capacidade=2)

    print("\n2. Pedindo a página 0 pela primeira vez:")
    cache.get_page(0)
    print(f"   misses={cache.misses}, hits={cache.hits}  (veio do disco: miss)")

    print("\n3. Pedindo a página 0 de novo:")
    cache.get_page(0)
    print(f"   misses={cache.misses}, hits={cache.hits}  (já estava na memória: hit)")

    print("\n4. Alterando a página 0 na memória...")
    pagina0 = cache.get_page(0)
    pagina0[:8] = b"DEMO_M2!"
    cache.mark_dirty(0)
    print(f"   Páginas sujas: {cache.dirty_pages}")

    print("\n5. Pedindo a página 1:")
    cache.get_page(1)
    print(f"   Páginas no cache: {cache.ordem}  (a mais antiga vem primeiro)")

    print("\n6. Usando a página 0 de novo (ela vira a mais recente):")
    cache.get_page(0)
    print(f"   Ordem de uso: {cache.ordem}")

    print("\n7. Pedindo a página 2 (cache cheio! sai a menos usada: a página 1):")
    cache.get_page(2)
    print(f"   Páginas no cache: {cache.ordem}")
    print(f"   A página 1 está no cache? {cache.contains(1)} (deve ser False)")
    print(f"   A página 0 está no cache? {cache.contains(0)} (deve ser True)")

    print(f"\n8. Taxa de acerto: {cache.hit_ratio:.0%}")

    print("\n9. Fechando o cache (grava as páginas sujas no disco)...")
    cache.close()

    # Confere se a alteração da página 0 realmente foi para o arquivo
    with open(caminho, "rb") as arquivo:
        primeiros_bytes = arquivo.read(8)
    if primeiros_bytes == b"DEMO_M2!":
        print("   [OK] A alteração da página 0 foi gravada no disco!")
    else:
        print("   [ERRO] A alteração não chegou no disco!")


def demonstracao_m3():
    print("\n" + "=" * 60)
    print("M3 - Índice em Árvore B+")
    print("=" * 60)

    caminho_tabela = os.path.join("data", "minidb_demo_m3_tabela.db")
    caminho_indice = os.path.join("data", "minidb_demo_m3_indice.db")
    for caminho in (caminho_tabela, caminho_indice):
        if os.path.exists(caminho):
            os.remove(caminho)

    # 1. Grava 1200 alunos na tabela (M1). O aluno de id N tem matrícula 2026000 + N.
    #    Cada registro vai para um (página, slot) e o índice guarda essa posição.
    total = 1200
    print(f"1. Gravando {total} alunos na tabela e guardando a posição de cada um no índice...")
    tabela = DiskStorage(caminho_tabela)

    # O índice usa o seu próprio arquivo, com o seu próprio cache (M2)
    cache_indice = BufferPool(DiskStorage(caminho_indice), capacidade=8)
    # max_chaves=10 deixa os nós pequenos, assim a árvore cresce e divide mesmo com poucos dados
    arvore = BPlusTree(cache_indice, max_chaves=10)

    ids = list(range(1, total + 1))
    random.Random(1).shuffle(ids)            # insere fora de ordem, como no mundo real
    for posicao, id_aluno in enumerate(ids):
        pagina = posicao // SLOTS_POR_PAGINA
        slot = posicao % SLOTS_POR_PAGINA
        grava_registro_slot(tabela, pagina, slot, id_aluno, 2026000 + id_aluno)
        arvore.inserir(id_aluno, pagina, slot)

    print(f"   A tabela ficou com {tabela.n_paginas} páginas.")
    print(f"   A árvore ficou com altura {arvore.altura()}: toda busca visita só {arvore.altura()} nós.")

    # 2. Equivalente a: SELECT * FROM aluno WHERE id = 842
    print("\n2. Buscando o aluno de id 842 (sem varrer a tabela):")
    posicao = arvore.buscar(842)
    print(f"   O índice diz: página {posicao[0]}, slot {posicao[1]}")
    id_lido, matricula_lida = le_registro_slot(tabela, posicao[0], posicao[1])
    print(f"   Lendo só esse slot da tabela: id={id_lido}, matrícula={matricula_lida}")
    if id_lido == 842 and matricula_lida == 2026842:
        print("   [OK] Achou o registro certo!")
    else:
        print("   [ERRO] O registro lido não é o do id 842!")

    print("\n3. Buscando um id que não existe (5000):")
    print(f"   Resultado: {arvore.buscar(5000)}  (None = não encontrado)")

    # 3. Confere se TODOS os ids estão no índice, em ordem
    todas = arvore.listar()
    ordenado = [chave for chave, _ in todas] == list(range(1, total + 1))
    print(f"\n4. O índice tem {len(todas)} chaves e elas estão em ordem? {ordenado}")

    # 4. Fecha e abre de novo: o índice precisa continuar valendo
    print("\n5. Fechando e abrindo o índice de novo (como se o programa reiniciasse)...")
    arvore.fecha()
    arvore = BPlusTree(BufferPool(DiskStorage(caminho_indice), capacidade=8))
    print(f"   Busca do id 842 depois de reabrir: {arvore.buscar(842)}")
    if arvore.buscar(842) == posicao:
        print("   [OK] O índice continuou no arquivo!")
    else:
        print("   [ERRO] O índice mudou depois de reabrir!")

    arvore.fecha()
    tabela.fecha()


def demonstracao_m4():
    print("\n" + "=" * 60)
    print("M4 - SQL: tokenizador, parser e catálogo")
    print("=" * 60)

    caminho = os.path.join("data", "minidb_demo_m4.db")
    if os.path.exists(caminho):
        os.remove(caminho)

    comando = "INSERT INTO aluno VALUES (1, 20260001, 'Ana');"
    print(f"1. O comando:  {comando}")
    print("   Tokenizador (quebra em peças):")
    for token in tokeniza(comando):
        print(f"     {token.tipo:<8} {token.valor!r}")
    print(f"   Parser (árvore sintática): {parseia(tokeniza(comando))}")

    print("\n2. Rodando comandos no banco (arquivo com catálogo na página 1):")
    banco = MiniDB(caminho)
    comandos = [
        "CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));",
        "INSERT INTO aluno VALUES (1, 20260001, 'Ana');",
        "INSERT INTO aluno VALUES (2, 20260002, 'Bruno');",
        "SELECT * FROM aluno;",
        "SELECT * FROM aluno WHERE id = 2;",
        "SELECT * FROM professor;",                       # tabela que não existe
        "INSERT INTO aluno VALUES (3, 20260003, 7);",     # tipo errado
        "INSERT INTO aluno VALUES (3, 20260003, 'Ana;",   # aspas não fechadas
    ]
    for texto in comandos:
        print(f"   minidb> {texto}")
        for linha in banco.executa(texto):
            print(f"   {linha}")
    banco.fecha()

    print("\n3. Fechando e abrindo o arquivo de novo (como se fosse outro processo):")
    banco = MiniDB(caminho)
    print(f"   Tabelas no catálogo: {list(banco.catalogo.tabelas)}")
    print("   minidb> SELECT * FROM aluno;")
    saida = banco.executa("SELECT * FROM aluno;")
    for linha in saida:
        print(f"   {linha}")
    banco.fecha()

    if saida == ["1|20260001|Ana", "2|20260002|Bruno", "(2 linhas)"]:
        print("   [OK] A tabela e as linhas continuaram no arquivo!")
    else:
        print("   [ERRO] Os dados mudaram depois de reabrir!")


def mostra_arvore(arvore):
    """Desenha a árvore nível por nível (a raiz em cima, as folhas embaixo)."""
    nivel = [arvore.raiz]
    while nivel:
        textos = []
        proximo_nivel = []
        for pagina in nivel:
            no = arvore._le_no(pagina)
            # A chave do índice é o id somado a 2^31 (para aceitar negativos): aqui voltamos ao id
            textos.append(str([chave - DESLOCAMENTO_INT for chave in no.chaves]))
            if not no.eh_folha:
                proximo_nivel += no.filhos
        print("      " + "   ".join(textos))
        nivel = proximo_nivel


def demonstracao_remocao():
    print("\n" + "=" * 60)
    print("Extra - DELETE, UPDATE e remoção na árvore B+")
    print("=" * 60)

    caminho = os.path.join("data", "minidb_demo_remocao.db")
    if os.path.exists(caminho):
        os.remove(caminho)

    # Nós pequenos (no máximo 4 chaves) para a árvore dividir e fundir com poucas linhas
    banco = MiniDB(caminho, max_chaves_indice=4)
    banco.executa("CREATE TABLE aluno (id INT, nome CHAR(10));")
    for id_aluno in range(10, 130, 10):
        banco.executa(f"INSERT INTO aluno VALUES ({id_aluno}, 'a{id_aluno}');")

    arvore = banco.catalogo.busca("aluno").arvore
    print("1. Tabela aluno com 12 linhas (id 10, 20, ..., 120). O índice (árvore B+) ficou assim:")
    mostra_arvore(arvore)
    print(f"   Cada nó tem no máximo {arvore.max_chaves} chaves e, fora a raiz, no mínimo {arvore.min_chaves}.")

    print("\n2. UPDATE: mudando o nome (a linha continua no mesmo lugar, o índice não muda):")
    print("   minidb> UPDATE aluno SET nome = 'Ana' WHERE id = 30;")
    resultado = banco.executa("UPDATE aluno SET nome = 'Ana' WHERE id = 30;")
    print(f"   {resultado[0]}")
    print(f"   SELECT ... WHERE id = 30: {banco.executa('SELECT * FROM aluno WHERE id = 30;')[0]}")

    print("\n3. UPDATE da chave: o id 120 vira 125 (sai uma chave do índice e entra outra):")
    print(f"   {banco.executa('UPDATE aluno SET id = 125 WHERE id = 120;')[0]}")
    print(f"   Depois: id 120 -> {banco.executa('SELECT * FROM aluno WHERE id = 120;')[0]}"
          f" | id 125 -> {banco.executa('SELECT * FROM aluno WHERE id = 125;')[0]}")
    print(f"   Chave repetida: {banco.executa('UPDATE aluno SET id = 100 WHERE id = 125;')[0]}")
    banco.executa("UPDATE aluno SET id = 120 WHERE id = 125;")        # volta ao normal

    passos = [
        ("DELETE FROM aluno WHERE id = 80;",
         "o nó [70, 80] ficou com 1 chave: o vizinho da direita tinha de sobra e emprestou uma"),
        ("DELETE FROM aluno WHERE id = 70;",
         "de novo: o nó ficou pequeno e pegou outra chave emprestada"),
        ("DELETE FROM aluno WHERE id <= 60;",
         "agora os vizinhos estão no mínimo: não dá para emprestar, então os nós se fundem"),
        ("DELETE FROM aluno WHERE id >= 110;",
         "outra fusão: a raiz fica sem chaves e a árvore perde um nível"),
    ]
    for numero, (comando, explicacao) in enumerate(passos, start=4):
        redistribuicoes = arvore.redistribuicoes
        fusoes = arvore.fusoes
        print(f"\n{numero}. minidb> {comando}")
        print(f"   {banco.executa(comando)[0]}  -> {explicacao}")
        print(f"   Redistribuições: {arvore.redistribuicoes - redistribuicoes}, "
              f"fusões: {arvore.fusoes - fusoes}, altura da árvore: {arvore.altura()}")
        mostra_arvore(arvore)

    print(f"\n8. Páginas que sobraram dos nós fundidos (livres para reaproveitar): {len(arvore.livres)}")
    print(f"   O que restou na tabela: {banco.executa('SELECT * FROM aluno;')}")

    print("\n9. Fechando e abrindo o banco de novo:")
    banco.fecha()
    banco = MiniDB(caminho)
    saida = banco.executa("SELECT * FROM aluno;")
    print(f"   {saida}")
    if saida == ["90|a90", "100|a100", "(2 linhas)"]:
        print("   [OK] As remoções e o índice continuaram no arquivo!")
    else:
        print("   [ERRO] Os dados mudaram depois de reabrir!")
    banco.fecha()


if __name__ == "__main__":
    demonstracao_m1()
    demonstracao_m2()
    demonstracao_m3()
    demonstracao_m4()
    demonstracao_remocao()
    print("\n" + "=" * 60)
    print("Demonstrações concluídas!")
    print("=" * 60)