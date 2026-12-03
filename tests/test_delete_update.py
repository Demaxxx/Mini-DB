"""Testes de DELETE e UPDATE, e do índice (árvore B+) que as tabelas ganham.

Aqui os índices usam nós pequenos (max_chaves_indice=4), assim poucas linhas
já fazem a árvore dividir, redistribuir e fundir nós.
"""

import os
import random
import struct
import tempfile
import unittest
from unittest import mock

from source import PAGE_SIZE, MiniDB, BPlusTree
from source.tabela import chave_do_indice, le_linhas_com_posicao


class BaseDeTestes(unittest.TestCase):

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.caminho = os.path.join(self.pasta.name, "dados.db")

    def tearDown(self):
        self.pasta.cleanup()

    def abre(self, **argumentos):
        argumentos.setdefault("max_chaves_indice", 4)
        return MiniDB(self.caminho, **argumentos)

    def cria_tabela_t(self, banco, quantidade):
        """Tabela t (id INT, nome CHAR(10)) com ids de 1 até `quantidade`."""
        banco.executa("CREATE TABLE t (id INT, nome CHAR(10));")
        for i in range(1, quantidade + 1):
            banco.executa(f"INSERT INTO t VALUES ({i}, 'n{i}');")

    def ids(self, banco, tabela="t"):
        """Ids que o SELECT * devolve, em ordem."""
        saida = banco.executa(f"SELECT * FROM {tabela};")
        return sorted(int(linha.split("|")[0]) for linha in saida[:-1])

    def confere_indice(self, banco, nome_da_tabela="t"):
        """O índice precisa ter exatamente uma chave para cada linha da tabela, apontando para o lugar certo."""
        tabela = banco.catalogo.busca(nome_da_tabela)
        linhas = le_linhas_com_posicao(banco.cache, tabela)
        arvore = tabela.arvore

        self.assertEqual(len(arvore.listar()), len(linhas))
        for pagina, slot, valores in linhas:
            self.assertEqual(arvore.buscar(chave_do_indice(valores[0])), (pagina, slot))

        # E a árvore em si tem que estar correta (ordem, mínimo de chaves, mesma altura)
        alturas = set()

        def visita(numero, nivel, eh_raiz):
            no = arvore._le_no(numero)
            self.assertEqual(no.chaves, sorted(no.chaves))
            self.assertLessEqual(len(no.chaves), arvore.max_chaves)
            if not eh_raiz:
                self.assertGreaterEqual(len(no.chaves), arvore.min_chaves)
            if no.eh_folha:
                alturas.add(nivel)
            else:
                self.assertEqual(len(no.filhos), len(no.chaves) + 1)
                for filho in no.filhos:
                    visita(filho, nivel + 1, False)

        visita(arvore.raiz, 1, True)
        self.assertEqual(len(alturas), 1)


class TestDelete(BaseDeTestes):

    def test_delete_com_where_na_chave(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 5)
            self.assertEqual(banco.executa("DELETE FROM t WHERE id = 3;"), ["OK 1"])
            self.assertEqual(self.ids(banco), [1, 2, 4, 5])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 3;"), ["(0 linhas)"])
            self.confere_indice(banco)

    def test_delete_de_linha_que_nao_existe_apaga_zero(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("DELETE FROM t WHERE id = 99;"), ["OK 0"])
            self.assertEqual(self.ids(banco), [1, 2, 3])

    def test_delete_sem_where_apaga_tudo(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 30)
            self.assertEqual(banco.executa("DELETE FROM t;"), ["OK 30"])
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["(0 linhas)"])
            tabela = banco.catalogo.busca("t")
            self.assertEqual(tabela.arvore.listar(), [])
            self.assertEqual(tabela.arvore.altura(), 1)          # a árvore encolheu até sobrar a raiz

    def test_delete_com_where_que_nao_e_a_chave(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 6)
            banco.executa("UPDATE t SET nome = 'par' WHERE id = 2;")
            banco.executa("UPDATE t SET nome = 'par' WHERE id = 4;")
            self.assertEqual(banco.executa("DELETE FROM t WHERE nome = 'par';"), ["OK 2"])
            self.assertEqual(self.ids(banco), [1, 3, 5, 6])
            self.confere_indice(banco)

    def test_delete_com_intervalo(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 40)
            self.assertEqual(banco.executa("DELETE FROM t WHERE id > 10;"), ["OK 30"])
            self.assertEqual(self.ids(banco), list(range(1, 11)))
            self.assertEqual(banco.executa("DELETE FROM t WHERE id <= 3;"), ["OK 3"])
            self.assertEqual(self.ids(banco), list(range(4, 11)))
            self.assertEqual(banco.executa("DELETE FROM t WHERE id <> 7;"), ["OK 6"])
            self.assertEqual(self.ids(banco), [7])
            self.confere_indice(banco)

    def test_delete_em_tabela_sem_indice(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE p (nome CHAR(10), idade INT);")        # a 1ª coluna é CHAR: sem índice
            banco.executa("INSERT INTO p VALUES ('Ana', 20); INSERT INTO p VALUES ('Ana', 30);")
            banco.executa("INSERT INTO p VALUES ('Bia', 40);")
            self.assertIsNone(banco.catalogo.busca("p").arvore)
            self.assertEqual(banco.executa("DELETE FROM p WHERE nome = 'Ana';"), ["OK 2"])
            self.assertEqual(banco.executa("SELECT * FROM p;"), ["Bia|40", "(1 linha)"])

    def test_delete_continua_depois_de_fechar_e_abrir(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 50)
            banco.executa("DELETE FROM t WHERE id > 5;")
        with self.abre() as banco:
            self.assertEqual(self.ids(banco), [1, 2, 3, 4, 5])
            self.confere_indice(banco)
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 30;"), ["(0 linhas)"])

    def test_o_delete_faz_a_arvore_redistribuir_e_fundir_nos(self):
        chamadas = {"esquerda": 0, "direita": 0, "fusao": 0}

        def conta(nome, original):
            def com_contagem(*argumentos):
                chamadas[nome] += 1
                return original(*argumentos)
            return com_contagem

        with self.abre() as banco:
            banco.executa("CREATE TABLE t (id INT, grupo CHAR(5));")
            for i in range(1, 101):
                grupo = "a" if i % 2 else "b"
                banco.executa(f"INSERT INTO t VALUES ({i}, '{grupo}');")
            altura_antes = banco.catalogo.busca("t").arvore.altura()

            with mock.patch.object(BPlusTree, "_pega_da_esquerda", conta("esquerda", BPlusTree._pega_da_esquerda)), \
                 mock.patch.object(BPlusTree, "_pega_da_direita", conta("direita", BPlusTree._pega_da_direita)), \
                 mock.patch.object(BPlusTree, "_funde", conta("fusao", BPlusTree._funde)):
                self.assertEqual(banco.executa("DELETE FROM t WHERE grupo = 'b';"), ["OK 50"])

            self.assertGreater(chamadas["direita"] + chamadas["esquerda"], 0)     # houve redistribuição
            self.assertGreater(chamadas["fusao"], 0)                              # e houve fusão
            self.assertEqual(self.ids(banco), list(range(1, 101, 2)))
            self.confere_indice(banco)

            banco.executa("DELETE FROM t WHERE id > 1;")
            self.assertLess(banco.catalogo.busca("t").arvore.altura(), altura_antes)   # a árvore perdeu níveis

    def test_delete_muitas_linhas_aleatorias_mantem_tudo_certo(self):
        sorteio = random.Random(5)
        with self.abre() as banco:
            self.cria_tabela_t(banco, 200)
            restam = set(range(1, 201))
            for _ in range(20):
                alvo = sorteio.choice(sorted(restam))
                self.assertEqual(banco.executa(f"DELETE FROM t WHERE id = {alvo};"), ["OK 1"])
                restam.discard(alvo)
            self.assertEqual(self.ids(banco), sorted(restam))
            banco.executa("DELETE FROM t WHERE id >= 100;")
            restam = {i for i in restam if i < 100}
            self.assertEqual(self.ids(banco), sorted(restam))
            self.confere_indice(banco)

    def test_slots_apagados_sao_reaproveitados(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 100)
            paginas = banco.disco.n_paginas
            banco.executa("DELETE FROM t;")
            for i in range(1, 101):
                banco.executa(f"INSERT INTO t VALUES ({i}, 'novo');")
            self.assertEqual(banco.disco.n_paginas, paginas)     # o arquivo não cresceu (dados nem índice)
            self.assertEqual(self.ids(banco), list(range(1, 101)))
            self.confere_indice(banco)

    def test_slot_apagado_fica_com_a_marca_de_apagado_nos_bytes(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            tabela = banco.catalogo.busca("t")
            banco.executa("DELETE FROM t WHERE id = 2;")
            banco.cache.flush()
            pagina = banco.cache.get_page(tabela.primeira_pagina)
            usados, apagados, proxima = struct.unpack_from("<HHI", pagina, 0)
            self.assertEqual((usados, apagados, proxima), (3, 1, 0))
            tamanho = tabela.tamanho_registro                     # 1 + 4 + 10 = 15
            self.assertEqual(tamanho, 15)
            self.assertEqual(pagina[16], 1)                       # slot 0: linha ativa
            self.assertEqual(pagina[16 + tamanho], 0)             # slot 1: apagado
            self.assertEqual(pagina[16 + 2 * tamanho], 1)         # slot 2: linha ativa

    def test_erros_do_delete(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("DELETE FROM x;"), ["ERRO: a tabela 'x' não existe"])
            self.assertIn("não existe na tabela", banco.executa("DELETE FROM t WHERE idade = 1;")[0])
            self.assertIn("é INT", banco.executa("DELETE FROM t WHERE id = 'a';")[0])
            self.assertEqual(self.ids(banco), [1, 2, 3])          # nada foi apagado


class TestUpdate(BaseDeTestes):

    def test_update_de_coluna_que_nao_e_a_chave(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            tabela = banco.catalogo.busca("t")
            local_antes = tabela.arvore.buscar(chave_do_indice(2))

            self.assertEqual(banco.executa("UPDATE t SET nome = 'Ana' WHERE id = 2;"), ["OK 1"])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 2;"), ["2|Ana", "(1 linha)"])
            self.assertEqual(tabela.arvore.buscar(chave_do_indice(2)), local_antes)    # a linha não mudou de lugar
            self.confere_indice(banco)

    def test_update_de_todas_as_linhas(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 4)
            self.assertEqual(banco.executa("UPDATE t SET nome = 'x';"), ["OK 4"])
            self.assertEqual(
                banco.executa("SELECT * FROM t;"), ["1|x", "2|x", "3|x", "4|x", "(4 linhas)"]
            )

    def test_update_com_where_que_nao_acha_nada(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("UPDATE t SET nome = 'x' WHERE id = 99;"), ["OK 0"])
            self.assertEqual(banco.executa("UPDATE t SET nome = 'x' WHERE nome = 'zzz';"), ["OK 0"])

    def test_update_de_varias_colunas(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE a (id INT, idade INT, nome CHAR(10));")
            banco.executa("INSERT INTO a VALUES (1, 20, 'Ana');")
            self.assertEqual(banco.executa("UPDATE a SET idade = 21, nome = 'Ana B' WHERE id = 1;"), ["OK 1"])
            self.assertEqual(banco.executa("SELECT * FROM a;"), ["1|21|Ana B", "(1 linha)"])

    def test_update_com_where_em_outra_coluna_e_intervalo(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 10)
            self.assertEqual(banco.executa("UPDATE t SET nome = 'alto' WHERE id > 7;"), ["OK 3"])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE nome = 'alto';")[-1], "(3 linhas)")

    def test_update_da_chave_muda_o_indice_e_a_linha_fica_no_mesmo_lugar(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 20)
            tabela = banco.catalogo.busca("t")
            local = tabela.arvore.buscar(chave_do_indice(3))

            self.assertEqual(banco.executa("UPDATE t SET id = 500 WHERE id = 3;"), ["OK 1"])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 3;"), ["(0 linhas)"])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 500;"), ["500|n3", "(1 linha)"])
            self.assertEqual(tabela.arvore.buscar(chave_do_indice(500)), local)
            self.assertIsNone(tabela.arvore.buscar(chave_do_indice(3)))
            self.confere_indice(banco)

    def test_update_da_chave_para_um_valor_que_ja_existe_da_erro_e_nao_muda_nada(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 5)
            saida = banco.executa("UPDATE t SET id = 4, nome = 'novo' WHERE id = 2;")
            self.assertEqual(len(saida), 1)
            self.assertIn("já existe uma linha com id = 4", saida[0])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 2;"), ["2|n2", "(1 linha)"])
            self.confere_indice(banco)

    def test_update_da_chave_de_varias_linhas_da_erro_e_nao_muda_nada(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 5)
            saida = banco.executa("UPDATE t SET id = 9;")
            self.assertIn("não dá para mudar a coluna 'id' de 5 linhas", saida[0])
            self.assertEqual(self.ids(banco), [1, 2, 3, 4, 5])
            self.confere_indice(banco)

    def test_update_da_chave_para_o_mesmo_valor_e_permitido(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("UPDATE t SET id = 2 WHERE id = 2;"), ["OK 1"])
            self.confere_indice(banco)

    def test_update_da_chave_sem_linhas_nao_da_erro(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("UPDATE t SET id = 1 WHERE id = 99;"), ["OK 0"])

    def test_update_em_tabela_sem_indice(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE p (nome CHAR(10), idade INT);")
            banco.executa("INSERT INTO p VALUES ('Ana', 20); INSERT INTO p VALUES ('Bia', 30);")
            self.assertEqual(banco.executa("UPDATE p SET nome = 'Zeca' WHERE nome = 'Ana';"), ["OK 1"])
            self.assertEqual(banco.executa("SELECT * FROM p;"), ["Zeca|20", "Bia|30", "(2 linhas)"])

    def test_update_continua_depois_de_fechar_e_abrir(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 30)
            banco.executa("UPDATE t SET nome = 'mudou' WHERE id = 10;")
            banco.executa("UPDATE t SET id = 1000 WHERE id = 11;")
        with self.abre() as banco:
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 10;"), ["10|mudou", "(1 linha)"])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 1000;"), ["1000|n11", "(1 linha)"])
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 11;"), ["(0 linhas)"])
            self.confere_indice(banco)

    def test_erros_do_update_sao_detectados_antes_de_mudar_qualquer_coisa(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("UPDATE x SET nome = 'a';"), ["ERRO: a tabela 'x' não existe"])
            self.assertIn("não existe na tabela", banco.executa("UPDATE t SET idade = 1;")[0])
            self.assertIn("aparece duas vezes", banco.executa("UPDATE t SET nome = 'a', nome = 'b';")[0])
            self.assertIn("é INT", banco.executa("UPDATE t SET id = 'a';")[0])
            self.assertIn("é CHAR(10)", banco.executa("UPDATE t SET nome = 5;")[0])
            self.assertIn("grande demais", banco.executa("UPDATE t SET nome = 'texto muito grande';")[0])
            self.assertIn("não cabe em INT", banco.executa("UPDATE t SET id = 99999999999 WHERE id = 1;")[0])
            self.assertIn("não existe na tabela", banco.executa("UPDATE t SET nome = 'a' WHERE idade = 1;")[0])
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["1|n1", "2|n2", "3|n3", "(3 linhas)"])


class TestIndiceNasTabelas(BaseDeTestes):

    def test_insert_com_primeira_coluna_repetida_da_erro(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            saida = banco.executa("INSERT INTO t VALUES (2, 'outro');")
            self.assertEqual(len(saida), 1)
            self.assertIn("já existe uma linha com id = 2", saida[0])
            self.assertEqual(banco.executa("SELECT * FROM t;")[-1], "(3 linhas)")
            self.confere_indice(banco)

    def test_tabela_sem_indice_aceita_primeira_coluna_repetida(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE p (nome CHAR(10));")
            banco.executa("INSERT INTO p VALUES ('Ana'); INSERT INTO p VALUES ('Ana');")
            self.assertEqual(banco.executa("SELECT * FROM p;")[-1], "(2 linhas)")

    def test_tabela_com_primeira_coluna_int_ganha_indice(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE a (id INT, nome CHAR(5)); CREATE TABLE b (nome CHAR(5), id INT);")
            self.assertIsNotNone(banco.catalogo.busca("a").arvore)
            self.assertIsNone(banco.catalogo.busca("b").arvore)

    def test_numeros_negativos_na_chave(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE n (id INT, nome CHAR(5));")
            for valor in (7, -5, 0, -2147483648, 2147483647):
                banco.executa(f"INSERT INTO n VALUES ({valor}, 'x');")
            self.assertEqual(banco.executa("SELECT * FROM n WHERE id = -5;"), ["-5|x", "(1 linha)"])
            self.assertEqual(banco.executa("SELECT * FROM n WHERE id = -2147483648;")[-1], "(1 linha)")
            # No índice a ordem é a dos números, mesmo os negativos
            arvore = banco.catalogo.busca("n").arvore
            self.assertEqual(
                [chave - 2 ** 31 for chave, _ in arvore.listar()],
                [-2147483648, -5, 0, 7, 2147483647],
            )
            self.assertEqual(banco.executa("DELETE FROM n WHERE id = -5;"), ["OK 1"])
            self.assertEqual(banco.executa("SELECT * FROM n;")[-1], "(4 linhas)")

    def test_where_com_numero_gigante_nao_acha_nada_e_nao_da_erro(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 3)
            self.assertEqual(banco.executa("SELECT * FROM t WHERE id = 99999999999;"), ["(0 linhas)"])
            self.assertEqual(banco.executa("DELETE FROM t WHERE id = -99999999999;"), ["OK 0"])

    def test_busca_pela_chave_usa_o_indice_e_le_poucas_paginas(self):
        with self.abre(max_chaves_indice=340) as banco:
            banco.executa("CREATE TABLE g (id INT, texto CHAR(200));")
            for i in range(1, 401):                                     # 400 linhas = 22 páginas de dados
                banco.executa(f"INSERT INTO g VALUES ({i}, 'x');")

            antes = banco.cache.hits + banco.cache.misses
            self.assertEqual(banco.executa("SELECT * FROM g WHERE id = 300;"), ["300|x", "(1 linha)"])
            com_indice = banco.cache.hits + banco.cache.misses - antes

            # Com ">=" não dá para usar o índice: a tabela inteira é lida
            antes = banco.cache.hits + banco.cache.misses
            self.assertEqual(banco.executa("SELECT * FROM g WHERE id >= 400;"), ["400|x", "(1 linha)"])
            sem_indice = banco.cache.hits + banco.cache.misses - antes

            self.assertLessEqual(com_indice, 4)          # raiz (1 nó), mais a página meta e a página da linha
            self.assertGreater(sem_indice, 20)           # varredura: passa por todas as páginas de dados

    def test_resultado_com_indice_e_igual_ao_da_varredura(self):
        with self.abre() as banco:
            self.cria_tabela_t(banco, 60)
            banco.executa("DELETE FROM t WHERE id > 40;")
            banco.executa("UPDATE t SET id = 700 WHERE id = 5;")
            for numero in (1, 5, 40, 41, 700, -3):
                por_indice = banco.executa(f"SELECT * FROM t WHERE id = {numero};")
                # O mesmo resultado, procurando linha por linha no SELECT * (sem usar o índice)
                por_varredura = [
                    linha for linha in banco.executa("SELECT * FROM t;")[:-1] if linha.split("|")[0] == str(numero)
                ]
                self.assertEqual(por_indice[:-1], por_varredura)

    def test_banco_de_versao_antiga_e_recusado_com_mensagem_clara(self):
        with self.abre():
            pass
        with open(self.caminho, "r+b") as arquivo:
            arquivo.seek(6)
            arquivo.write(struct.pack("<H", 1))          # como se fosse um banco do M4 (versão 1)
        with self.assertRaises(ValueError) as contexto:
            MiniDB(self.caminho)
        self.assertIn("outra versão", str(contexto.exception))
        os.remove(self.caminho)                          # o arquivo foi fechado

    def test_varias_tabelas_cada_uma_com_o_seu_indice(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE a (id INT, x CHAR(5)); CREATE TABLE b (id INT, y CHAR(5));")
            for i in range(1, 31):
                banco.executa(f"INSERT INTO a VALUES ({i}, 'a');")
                banco.executa(f"INSERT INTO b VALUES ({i * 10}, 'b');")
            banco.executa("DELETE FROM a WHERE id > 5;")
            self.assertEqual(banco.executa("SELECT * FROM a;")[-1], "(5 linhas)")
            self.assertEqual(banco.executa("SELECT * FROM b WHERE id = 300;"), ["300|b", "(1 linha)"])
            self.confere_indice(banco, "a")
            self.confere_indice(banco, "b")


class TestComparandoComUmModelo(BaseDeTestes):
    """Faz milhares de comandos aleatórios e compara com um dicionário do Python."""

    def test_comandos_aleatorios(self):
        for semente in range(4):
            sorteio = random.Random(semente)
            modelo = {}                                   # id -> nome
            if os.path.exists(self.caminho):
                os.remove(self.caminho)

            with self.abre(capacidade_cache=3) as banco:
                banco.executa("CREATE TABLE t (id INT, nome CHAR(10));")

                for passo in range(250):
                    escolha = sorteio.random()
                    numero = sorteio.randrange(-20, 80)

                    if escolha < 0.40:                                          # INSERT
                        saida = banco.executa(f"INSERT INTO t VALUES ({numero}, 'v{passo}');")
                        if numero in modelo:
                            self.assertIn("já existe", saida[0])
                        else:
                            self.assertEqual(saida, ["OK 1"])
                            modelo[numero] = f"v{passo}"
                    elif escolha < 0.65:                                        # DELETE de uma linha
                        saida = banco.executa(f"DELETE FROM t WHERE id = {numero};")
                        self.assertEqual(saida, [f"OK {1 if numero in modelo else 0}"])
                        modelo.pop(numero, None)
                    elif escolha < 0.75:                                        # DELETE de um intervalo
                        saida = banco.executa(f"DELETE FROM t WHERE id >= {numero} ;")
                        apagadas = [k for k in modelo if k >= numero]
                        self.assertEqual(saida, [f"OK {len(apagadas)}"])
                        for chave in apagadas:
                            del modelo[chave]
                    elif escolha < 0.90:                                        # UPDATE da coluna comum
                        saida = banco.executa(f"UPDATE t SET nome = 'u{passo}' WHERE id = {numero};")
                        self.assertEqual(saida, [f"OK {1 if numero in modelo else 0}"])
                        if numero in modelo:
                            modelo[numero] = f"u{passo}"
                    else:                                                       # UPDATE da chave
                        novo = sorteio.randrange(-20, 80)
                        saida = banco.executa(f"UPDATE t SET id = {novo} WHERE id = {numero};")
                        if numero not in modelo:
                            self.assertEqual(saida, ["OK 0"])
                        elif novo != numero and novo in modelo:
                            self.assertIn("já existe", saida[0])
                        else:
                            self.assertEqual(saida, ["OK 1"])
                            modelo[novo] = modelo.pop(numero)

                    if passo % 25 == 0:
                        self.confere_igual_ao_modelo(banco, modelo)

                self.confere_igual_ao_modelo(banco, modelo)

            with self.abre() as banco:                                          # e depois de reabrir
                self.confere_igual_ao_modelo(banco, modelo)

    def confere_igual_ao_modelo(self, banco, modelo):
        saida = banco.executa("SELECT * FROM t;")
        linhas = sorted(saida[:-1], key=lambda linha: int(linha.split("|")[0]))
        esperado = [f"{chave}|{nome}" for chave, nome in sorted(modelo.items())]
        self.assertEqual(linhas, esperado)
        self.confere_indice(banco)
        for chave, nome in modelo.items():
            self.assertEqual(banco.executa(f"SELECT * FROM t WHERE id = {chave};")[0], f"{chave}|{nome}")


if __name__ == "__main__":
    unittest.main()
