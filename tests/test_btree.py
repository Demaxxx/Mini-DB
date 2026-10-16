"""Testes do M3: Árvore B+ (busca, inserção, divisão de nós e persistência)."""

import os
import random
import struct
import tempfile
import unittest

from source import (
    PAGE_SIZE,
    MAX_CHAVES,
    DiskStorage,
    BufferPool,
    BPlusTree,
)


def abre_arvore(caminho, max_chaves=4, capacidade_cache=4):
    """Abre (ou cria) um índice. Devolve a árvore; fechar com arvore.fecha()."""
    disco = DiskStorage(caminho)
    cache = BufferPool(disco, capacidade=capacidade_cache)
    try:
        return BPlusTree(cache, max_chaves=max_chaves)
    except ValueError:
        disco.fecha()       # se a árvore não abriu, fecha o arquivo antes de repassar o erro
        raise


class TestArvoreBMais(unittest.TestCase):

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.caminho = os.path.join(self.pasta.name, "indice.db")

    def tearDown(self):
        self.pasta.cleanup()

    # ---------------- Árvore vazia e busca simples ----------------

    def test_arvore_nova_esta_vazia(self):
        with abre_arvore(self.caminho) as arvore:
            self.assertEqual(arvore.listar(), [])
            self.assertEqual(arvore.altura(), 1)
            self.assertIsNone(arvore.buscar(42))

    def test_insere_e_busca_uma_chave(self):
        with abre_arvore(self.caminho) as arvore:
            arvore.inserir(42, 812, 7)
            self.assertEqual(arvore.buscar(42), (812, 7))

    def test_buscar_chave_que_nao_existe_devolve_none(self):
        with abre_arvore(self.caminho) as arvore:
            arvore.inserir(10, 0, 0)
            self.assertIsNone(arvore.buscar(11))

    def test_chave_repetida_da_erro_e_nao_muda_nada(self):
        with abre_arvore(self.caminho) as arvore:
            arvore.inserir(5, 1, 1)
            with self.assertRaises(ValueError):
                arvore.inserir(5, 2, 2)
            self.assertEqual(arvore.buscar(5), (1, 1))
            self.assertEqual(len(arvore.listar()), 1)

    def test_valores_invalidos_dao_erro(self):
        with abre_arvore(self.caminho) as arvore:
            with self.assertRaises(ValueError):
                arvore.inserir(-1, 0, 0)          # chave negativa
            with self.assertRaises(ValueError):
                arvore.inserir(1, -1, 0)          # página negativa
            with self.assertRaises(ValueError):
                arvore.inserir(1, 0, 510)         # slot não existe (vai de 0 a 509)
            with self.assertRaises(ValueError):
                arvore.inserir(2 ** 32, 0, 0)     # não cabe em 4 bytes
            with self.assertRaises(ValueError):
                arvore.buscar(-5)

    def test_max_chaves_invalido_da_erro(self):
        with self.assertRaises(ValueError):
            abre_arvore(self.caminho, max_chaves=2)
        os.remove(self.caminho)
        with self.assertRaises(ValueError):
            abre_arvore(self.caminho, max_chaves=MAX_CHAVES + 1)

    # ---------------- Divisão de nós ----------------

    def test_folha_divide_quando_passa_do_limite(self):
        with abre_arvore(self.caminho, max_chaves=3) as arvore:
            for chave in (10, 20, 30):
                arvore.inserir(chave, 0, 0)
            self.assertEqual(arvore.altura(), 1)       # ainda só a raiz (folha)

            arvore.inserir(40, 0, 0)                   # 4 chaves > 3: divide!
            self.assertEqual(arvore.altura(), 2)       # ganhou um nível

            raiz = arvore._le_no(arvore.raiz)
            self.assertFalse(raiz.eh_folha)
            self.assertEqual(raiz.chaves, [30])        # a chave 30 foi copiada para cima

            esquerda = arvore._le_no(raiz.filhos[0])
            direita = arvore._le_no(raiz.filhos[1])
            self.assertEqual(esquerda.chaves, [10, 20])
            self.assertEqual(direita.chaves, [30, 40])
            self.assertEqual(esquerda.proximo, raiz.filhos[1])   # fila de folhas

    def test_raiz_interna_tambem_divide_e_a_altura_chega_a_3(self):
        with abre_arvore(self.caminho, max_chaves=3) as arvore:
            for chave in range(10, 110, 10):           # 10, 20, ..., 100
                arvore.inserir(chave, 0, 0)

            self.assertEqual(arvore.altura(), 3)
            raiz = arvore._le_no(arvore.raiz)
            self.assertEqual(raiz.chaves, [70])        # a chave do meio SUBIU de vez
            self.assertEqual(len(raiz.filhos), 2)

    def test_todas_as_chaves_continuam_la_depois_das_divisoes(self):
        with abre_arvore(self.caminho, max_chaves=3) as arvore:
            for chave in range(1, 51):
                arvore.inserir(chave, chave, chave % 100)
            for chave in range(1, 51):
                self.assertEqual(arvore.buscar(chave), (chave, chave % 100))

    # ---------------- Ordem de inserção ----------------

    def confere_arvore_inteira(self, arvore, chaves_esperadas):
        """Confere tudo que uma árvore B+ correta precisa ter."""
        # 1) listar() devolve todas as chaves, em ordem, sem repetir
        self.assertEqual([c for c, _ in arvore.listar()], sorted(chaves_esperadas))

        # 2) nenhum nó passa do limite, os nós (menos a raiz) não ficam
        #    muito vazios e todas as folhas estão na mesma altura
        alturas_das_folhas = set()

        def visita(pagina, nivel, eh_raiz):
            no = arvore._le_no(pagina)
            self.assertLessEqual(len(no.chaves), arvore.max_chaves)
            self.assertEqual(no.chaves, sorted(no.chaves))
            if not eh_raiz:
                self.assertGreaterEqual(len(no.chaves), arvore.max_chaves // 2)
            if no.eh_folha:
                alturas_das_folhas.add(nivel)
            else:
                self.assertEqual(len(no.filhos), len(no.chaves) + 1)
                for filho in no.filhos:
                    visita(filho, nivel + 1, False)

        visita(arvore.raiz, 1, True)
        self.assertEqual(alturas_das_folhas, {arvore.altura()})

    def test_insercao_em_ordem_crescente(self):
        with abre_arvore(self.caminho, max_chaves=4) as arvore:
            for chave in range(1, 201):
                arvore.inserir(chave, 0, 0)
            self.confere_arvore_inteira(arvore, range(1, 201))

    def test_insercao_em_ordem_decrescente(self):
        with abre_arvore(self.caminho, max_chaves=4) as arvore:
            for chave in range(200, 0, -1):
                arvore.inserir(chave, 0, 0)
            self.confere_arvore_inteira(arvore, range(1, 201))

    def test_insercao_em_ordem_aleatoria(self):
        chaves = list(range(1, 501))
        random.Random(123).shuffle(chaves)          # sempre a mesma "bagunça"
        with abre_arvore(self.caminho, max_chaves=5) as arvore:
            for chave in chaves:
                arvore.inserir(chave, chave, 0)
            self.confere_arvore_inteira(arvore, chaves)
            for chave in chaves:
                self.assertEqual(arvore.buscar(chave), (chave, 0))

    def test_funciona_com_cache_minusculo(self):
        # Com cache de 2 páginas a árvore vai ao disco o tempo todo, mas deve funcionar igual
        with abre_arvore(self.caminho, max_chaves=4, capacidade_cache=2) as arvore:
            for chave in range(1, 101):
                arvore.inserir(chave, 0, 0)
            self.confere_arvore_inteira(arvore, range(1, 101))

    def test_arvore_com_limite_padrao(self):
        # 1000 chaves com o limite padrão (340 por folha): a raiz vira interna
        with abre_arvore(self.caminho, max_chaves=MAX_CHAVES) as arvore:
            for chave in range(1000):
                arvore.inserir(chave, chave // 510, chave % 510)
            self.assertEqual(arvore.altura(), 2)
            self.assertEqual(arvore.buscar(999), (1, 489))
            self.confere_arvore_inteira(arvore, range(1000))

    # ---------------- Persistência ----------------

    def test_dados_continuam_depois_de_fechar_e_abrir(self):
        chaves = list(range(1, 121))
        random.Random(7).shuffle(chaves)

        with abre_arvore(self.caminho, max_chaves=4) as arvore:
            for chave in chaves:
                arvore.inserir(chave, chave * 2, chave % 100)

        # Abre de novo (como se o programa tivesse reiniciado)
        with abre_arvore(self.caminho, max_chaves=99) as arvore:
            self.assertEqual(arvore.max_chaves, 4)       # vale o que está gravado no arquivo
            self.confere_arvore_inteira(arvore, chaves)
            for chave in chaves:
                self.assertEqual(arvore.buscar(chave), (chave * 2, chave % 100))

            # e dá para continuar inserindo
            arvore.inserir(1000, 5, 5)
            self.assertEqual(arvore.buscar(1000), (5, 5))

    def test_arquivo_que_nao_e_indice_da_erro(self):
        with DiskStorage(self.caminho) as disco:
            disco.aloca()                                # só uma página de zeros
        with self.assertRaises(ValueError):
            abre_arvore(self.caminho)

    # ---------------- Como o nó fica na página ----------------

    def test_folha_nos_bytes_da_pagina(self):
        with abre_arvore(self.caminho) as arvore:
            arvore.inserir(42, 812, 7)

        with open(self.caminho, "rb") as arquivo:
            dados = arquivo.read()

        self.assertEqual(len(dados), 2 * PAGE_SIZE)      # página 0 (meta) + página 1 (raiz)

        # Página 0 (meta): assinatura, página da raiz (1), máximo de chaves (4)
        self.assertEqual(struct.unpack_from("<4sII", dados, 0), (b"BPT1", 1, 4))

        # Página 1 (folha): tipo=1, 1 chave, sem próxima folha
        pagina1 = PAGE_SIZE
        self.assertEqual(struct.unpack_from("<BxHI", dados, pagina1), (1, 1, 0))
        # A entrada começa depois dos 16 bytes do cabeçalho: chave, página, slot
        self.assertEqual(struct.unpack_from("<III", dados, pagina1 + 16), (42, 812, 7))

    def test_no_interno_nos_bytes_da_pagina(self):
        with abre_arvore(self.caminho, max_chaves=3) as arvore:
            for chave in (10, 20, 30, 40):
                arvore.inserir(chave, 0, 0)
            raiz = arvore.raiz
            filhos = arvore._le_no(raiz).filhos

        with open(self.caminho, "rb") as arquivo:
            arquivo.seek(raiz * PAGE_SIZE)
            pagina = arquivo.read(PAGE_SIZE)

        self.assertEqual(struct.unpack_from("<BxHI", pagina, 0), (2, 1, 0))   # interno, 1 chave
        self.assertEqual(struct.unpack_from("<I", pagina, 16)[0], filhos[0])  # filho 0
        self.assertEqual(struct.unpack_from("<II", pagina, 20), (30, filhos[1]))  # chave 30 + filho 1


if __name__ == "__main__":
    unittest.main()
