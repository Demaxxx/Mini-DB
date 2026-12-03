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


def forma(arvore, pagina=None):
    """Desenha a árvore em listas: folha = lista de chaves; nó interno = (chaves, [filhos])."""
    no = arvore._le_no(arvore.raiz if pagina is None else pagina)
    if no.eh_folha:
        return no.chaves
    return (no.chaves, [forma(arvore, filho) for filho in no.filhos])


class TestRemocao(unittest.TestCase):
    """Remoção na árvore B+, com redistribuição (empréstimo) e fusão de nós."""

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.caminho = os.path.join(self.pasta.name, "indice.db")
        # Registrado ANTES dos fechamentos feitos com addCleanup nos testes: as limpezas rodam
        # de trás para frente, então a pasta só é apagada depois que os arquivos foram fechados
        # (no Windows não dá para apagar um arquivo que ainda está aberto).
        self.addCleanup(self.pasta.cleanup)

    def arvore_com(self, chaves, max_chaves):
        arvore = abre_arvore(self.caminho, max_chaves=max_chaves)
        self.addCleanup(arvore.fecha)
        for chave in chaves:
            arvore.inserir(chave, chave, chave % 100)
        return arvore

    def confere_tudo(self, arvore, esperado):
        """Confere o que uma árvore B+ correta precisa ter, depois de qualquer operação."""
        folhas = []

        def visita(pagina, nivel, baixo, alto, eh_raiz):
            no = arvore._le_no(pagina)
            self.assertEqual(no.chaves, sorted(no.chaves))
            self.assertLessEqual(len(no.chaves), arvore.max_chaves)
            if not eh_raiz:
                self.assertGreaterEqual(len(no.chaves), arvore.min_chaves)
            for chave in no.chaves:                       # chaves dentro dos limites que o pai marcou
                self.assertTrue(baixo is None or chave >= baixo)
                self.assertTrue(alto is None or chave < alto)
            if no.eh_folha:
                folhas.append((pagina, nivel, no))
                return
            self.assertEqual(len(no.filhos), len(no.chaves) + 1)
            limites = [baixo] + no.chaves + [alto]
            for k, filho in enumerate(no.filhos):
                visita(filho, nivel + 1, limites[k], limites[k + 1], False)

        visita(arvore.raiz, 1, None, None, True)
        self.assertEqual(len({nivel for _, nivel, _ in folhas}), 1)       # todas na mesma altura
        for k, (_, _, folha) in enumerate(folhas):                        # fila de folhas intacta
            proxima = folhas[k + 1][0] if k + 1 < len(folhas) else 0
            self.assertEqual(folha.proximo, proxima)
        self.assertEqual([c for c, _ in arvore.listar()], sorted(esperado))
        for chave, valor in esperado.items():
            self.assertEqual(arvore.buscar(chave), valor)

    # ---------------- Casos simples ----------------

    def test_remover_devolve_a_posicao_e_a_chave_some(self):
        arvore = self.arvore_com([10, 20, 30], max_chaves=4)
        self.assertEqual(arvore.remover(20), (20, 20))
        self.assertIsNone(arvore.buscar(20))
        self.assertEqual([c for c, _ in arvore.listar()], [10, 30])

    def test_remover_chave_que_nao_existe_devolve_none_e_nao_muda_nada(self):
        arvore = self.arvore_com(range(10, 110, 10), max_chaves=3)
        antes = forma(arvore)
        self.assertIsNone(arvore.remover(55))
        self.assertIsNone(arvore.remover(1000))
        self.assertEqual(forma(arvore), antes)

    def test_remover_de_arvore_vazia(self):
        arvore = self.arvore_com([], max_chaves=4)
        self.assertIsNone(arvore.remover(1))

    def test_remover_valida_a_chave(self):
        arvore = self.arvore_com([1], max_chaves=4)
        with self.assertRaises(ValueError):
            arvore.remover(-1)

    def test_remover_sem_deixar_no_pequeno_nao_mexe_na_estrutura(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50], max_chaves=4)    # [30] -> [10,20] [30,40,50]
        arvore.remover(50)                                              # [30,40] ainda tem o mínimo (2)
        self.assertEqual(forma(arvore), ([30], [[10, 20], [30, 40]]))

    def test_remover_tudo_deixa_a_arvore_vazia_com_altura_1(self):
        chaves = list(range(1, 41))
        arvore = self.arvore_com(chaves, max_chaves=3)
        for chave in chaves:
            arvore.remover(chave)
        self.assertEqual(arvore.listar(), [])
        self.assertEqual(arvore.altura(), 1)

    # ---------------- Redistribuição (empréstimo entre vizinhos) ----------------

    def test_folha_pega_emprestado_do_vizinho_da_direita(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50], max_chaves=4)    # [30] -> [10,20] [30,40,50]
        arvore.remover(10)          # a folha da esquerda fica com 1 chave (mínimo é 2)
        # O vizinho da direita tinha 3: empresta o 30, e a chave guia do pai passa a ser 40
        self.assertEqual(forma(arvore), ([40], [[20, 30], [40, 50]]))

    def test_folha_pega_emprestado_do_vizinho_da_esquerda(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50, 25, 28], max_chaves=4)   # [30] -> [10,20,25,28] [30,40,50]
        arvore.remover(30)
        arvore.remover(40)          # a folha da direita fica só com [50]
        # O vizinho da esquerda tinha 4: empresta o 28, e a chave guia do pai passa a ser 28
        self.assertEqual(forma(arvore), ([28], [[10, 20, 25], [28, 50]]))

    def test_no_interno_pega_emprestado_do_vizinho_da_esquerda(self):
        arvore = self.arvore_com(range(10, 110, 10), max_chaves=3)
        self.assertEqual(forma(arvore), (
            [70], [([30, 50], [[10, 20], [30, 40], [50, 60]]), ([90], [[70, 80], [90, 100]])]
        ))
        for chave in (100, 90, 80):
            arvore.remover(chave)
        # O nó interno da direita ficou sem chaves; o da esquerda tinha 2, então empresta:
        # a chave 50 sobe para a raiz, a 70 (que estava na raiz) desce para a direita.
        self.assertEqual(forma(arvore), (
            [50], [([30], [[10, 20], [30, 40]]), ([70], [[50, 60], [70]])]
        ))

    def test_no_interno_pega_emprestado_do_vizinho_da_direita(self):
        arvore = self.arvore_com(range(10, 130, 10), max_chaves=3)      # 10, 20, ..., 120
        for chave in (10, 20, 30, 40):
            arvore.remover(chave)
        self.assertEqual(forma(arvore), (
            [70], [([60], [[50], [60]]), ([90, 110], [[70, 80], [90, 100], [110, 120]])]
        ))

        arvore.remover(50)
        # As folhas [50] e [60] se fundem e o nó interno da esquerda fica sem chaves.
        # O da direita tinha 2, então empresta: a chave 70 desce da raiz e a 90 sobe.
        self.assertEqual(forma(arvore), (
            [90], [([70], [[60], [70, 80]]), ([110], [[90, 100], [110, 120]])]
        ))

    # ---------------- Fusão ----------------

    def test_fusao_de_folhas_com_o_vizinho_da_esquerda_e_a_arvore_perde_um_nivel(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50], max_chaves=4)    # [30] -> [10,20] [30,40,50]
        arvore.remover(50)
        arvore.remover(40)          # sobra [30], e o vizinho da esquerda está no mínimo (2): não dá para emprestar
        self.assertEqual(forma(arvore), [10, 20, 30])       # os dois viraram um só, que agora é a raiz
        self.assertEqual(arvore.altura(), 1)

    def test_fusao_de_folhas_com_o_vizinho_da_direita(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50], max_chaves=4)
        arvore.remover(50)
        arvore.remover(20)          # sobra [10]; não tem vizinho na esquerda e o da direita está no mínimo
        self.assertEqual(forma(arvore), [10, 30, 40])
        self.assertEqual(arvore.altura(), 1)

    def test_fusao_de_nos_internos(self):
        arvore = self.arvore_com(range(10, 110, 10), max_chaves=3)
        for chave in (60, 50, 40, 100, 90, 80):
            arvore.remover(chave)
        # Os dois nós internos se fundiram (a chave 70 da raiz desceu para o meio) e a raiz antiga sumiu
        self.assertEqual(forma(arvore), ([30, 70], [[10, 20], [30], [70]]))
        self.assertEqual(arvore.altura(), 2)

    def test_fila_de_folhas_continua_certa_depois_de_fusoes(self):
        chaves = list(range(1, 61))
        arvore = self.arvore_com(chaves, max_chaves=3)
        esperado = {c: (c, c % 100) for c in chaves}
        for chave in range(1, 61, 3):                    # tira uma de cada três
            arvore.remover(chave)
            del esperado[chave]
            self.confere_tudo(arvore, esperado)

    # ---------------- Páginas livres ----------------

    def test_pagina_do_no_que_sumiu_vai_para_a_lista_de_livres(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50], max_chaves=4)    # raiz na página 3, folhas nas 1 e 2
        arvore.remover(50)
        arvore.remover(40)
        self.assertEqual(sorted(arvore.livres), [2, 3])    # a folha absorvida e a raiz antiga

    def test_paginas_livres_sao_reaproveitadas(self):
        arvore = self.arvore_com(range(1, 101), max_chaves=3)
        paginas_do_arquivo = arvore.cache.pager.n_paginas

        for ciclo in range(5):                           # apaga tudo e insere tudo de novo, várias vezes
            for chave in range(1, 101):
                arvore.remover(chave)
            for chave in range(1, 101):
                arvore.inserir(chave, 0, 0)

        self.assertEqual(arvore.cache.pager.n_paginas, paginas_do_arquivo)    # o arquivo não cresceu

    def test_pagina_livre_fica_zerada(self):
        arvore = self.arvore_com([10, 20, 30, 40, 50], max_chaves=4)
        arvore.remover(50)
        arvore.remover(40)
        for livre in arvore.livres:
            self.assertEqual(arvore.cache.get_page(livre), bytearray(PAGE_SIZE))

    def test_lista_de_livres_continua_depois_de_fechar_e_abrir(self):
        arvore = abre_arvore(self.caminho, max_chaves=3)
        for chave in range(1, 31):
            arvore.inserir(chave, 0, 0)
        for chave in range(1, 31):
            arvore.remover(chave)
        livres = sorted(arvore.livres)
        self.assertGreater(len(livres), 0)
        arvore.fecha()

        arvore = abre_arvore(self.caminho)
        self.addCleanup(arvore.fecha)
        self.assertEqual(sorted(arvore.livres), livres)
        total = arvore.cache.pager.n_paginas
        for chave in range(1, 31):
            arvore.inserir(chave, 0, 0)
        self.assertEqual(arvore.cache.pager.n_paginas, total)           # só usou páginas livres

    # ---------------- Persistência ----------------

    def test_remocoes_continuam_depois_de_fechar_e_abrir(self):
        arvore = abre_arvore(self.caminho, max_chaves=4)
        for chave in range(1, 101):
            arvore.inserir(chave, chave, 0)
        for chave in range(1, 101, 2):                    # tira todas as ímpares
            arvore.remover(chave)
        arvore.fecha()

        arvore = abre_arvore(self.caminho)
        self.addCleanup(arvore.fecha)
        self.confere_tudo(arvore, {c: (c, 0) for c in range(2, 101, 2)})

    def test_arvore_antiga_do_m3_continua_abrindo(self):
        # Uma página meta do M3 tem só 12 bytes preenchidos: a lista de livres vem zerada
        arvore = abre_arvore(self.caminho, max_chaves=4)
        arvore.inserir(1, 1, 1)
        arvore.fecha()
        with open(self.caminho, "r+b") as arquivo:
            arquivo.seek(12)
            arquivo.write(bytes(4))                       # como se esse campo não existisse
        arvore = abre_arvore(self.caminho)
        self.addCleanup(arvore.fecha)
        self.assertEqual(arvore.buscar(1), (1, 1))
        self.assertEqual(arvore.livres, [])

    # ---------------- Árvore dentro do arquivo do banco ----------------

    def test_arvore_no_meio_de_um_arquivo_com_outras_paginas(self):
        with DiskStorage(self.caminho) as disco:
            cache = BufferPool(disco, capacidade=4)
            for _ in range(5):
                cache.nova_pagina()                       # páginas 0 a 4 são "de outra coisa"
            arvore = BPlusTree(cache, max_chaves=3, nova=True)
            self.assertEqual(arvore.pagina_meta, 5)
            for chave in range(1, 31):
                arvore.inserir(chave, chave, 0)
            for chave in range(1, 31, 2):
                arvore.remover(chave)
            cache.flush()

            outra = BPlusTree(cache, pagina_meta=5)       # abre a mesma árvore pela página meta
            self.assertEqual([c for c, _ in outra.listar()], list(range(2, 31, 2)))
            self.assertEqual(cache.get_page(0), bytearray(PAGE_SIZE))   # as outras páginas ficaram intactas

    # ---------------- Teste de estresse ----------------

    def test_insercoes_e_remocoes_aleatorias_mantem_a_arvore_correta(self):
        for max_chaves in (3, 4, 5, 6, 9):
            for semente in range(4):
                sorteio = random.Random(semente * 100 + max_chaves)
                arvore = abre_arvore(self.caminho, max_chaves=max_chaves)
                esperado = {}

                for passo in range(400):
                    if sorteio.random() < 0.55 or not esperado:
                        chave = sorteio.randrange(0, 120)
                        if chave in esperado:
                            with self.assertRaises(ValueError):
                                arvore.inserir(chave, 1, 1)
                        else:
                            valor = (sorteio.randrange(100), sorteio.randrange(500))
                            arvore.inserir(chave, *valor)
                            esperado[chave] = valor
                    else:
                        chave = sorteio.choice(list(esperado))
                        self.assertEqual(arvore.remover(chave), esperado.pop(chave))
                    if passo % 40 == 0:
                        self.confere_tudo(arvore, esperado)

                self.confere_tudo(arvore, esperado)
                arvore.fecha()
                os.remove(self.caminho)


if __name__ == "__main__":
    unittest.main()