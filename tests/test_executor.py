"""Testes do M4: catálogo, análise semântica e execução dos comandos (CREATE, INSERT, SELECT)."""

import os
import struct
import tempfile
import unittest

from source import PAGE_SIZE, DiskStorage, MiniDB
from source.catalogo import MAX_TABELAS, MAX_COLUNAS, MAX_CHAR

SCRIPT_ALUNOS = """
CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));
INSERT INTO aluno VALUES (1, 20260001, 'Ana');
INSERT INTO aluno VALUES (2, 20260002, 'Bruno');
"""


class TestExecutor(unittest.TestCase):

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.caminho = os.path.join(self.pasta.name, "dados.db")

    def tearDown(self):
        self.pasta.cleanup()

    def abre(self, **argumentos):
        return MiniDB(self.caminho, **argumentos)

    def cria_alunos(self):
        with self.abre() as banco:
            banco.executa(SCRIPT_ALUNOS)

    # ---------------- O caso da meta do M4 ----------------

    def test_meta_do_m4(self):
        with self.abre() as banco:
            self.assertEqual(
                banco.executa("CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));"),
                ["OK"],
            )
            self.assertEqual(banco.executa("INSERT INTO aluno VALUES (1, 20260001, 'Ana');"), ["OK 1"])
            self.assertEqual(banco.executa("INSERT INTO aluno VALUES (2, 20260002, 'Bruno');"), ["OK 1"])

        # "Outro processo": fecha e abre o arquivo de novo
        with self.abre() as banco:
            self.assertEqual(
                banco.executa("SELECT * FROM aluno;"),
                ["1|20260001|Ana", "2|20260002|Bruno", "(2 linhas)"],
            )

    def test_select_com_uma_linha_usa_singular(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (x INT); INSERT INTO t VALUES (5);")
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["5", "(1 linha)"])

    def test_select_de_tabela_vazia(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (x INT);")
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["(0 linhas)"])

    def test_varios_comandos_no_mesmo_texto(self):
        with self.abre() as banco:
            saida = banco.executa(SCRIPT_ALUNOS + "SELECT * FROM aluno;")
        self.assertEqual(
            saida,
            ["OK", "OK 1", "OK 1", "1|20260001|Ana", "2|20260002|Bruno", "(2 linhas)"],
        )

    def test_ultimo_comando_sem_ponto_e_virgula_roda(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (x INT);")
            self.assertEqual(banco.executa("INSERT INTO t VALUES (1)"), ["OK 1"])

    def test_texto_so_com_espacos_e_comentarios_nao_faz_nada(self):
        with self.abre() as banco:
            self.assertEqual(banco.executa(""), [])
            self.assertEqual(banco.executa("  \n -- só um comentário\n ;;"), [])

    def test_maiusculas_e_minusculas(self):
        with self.abre() as banco:
            saida = banco.executa(
                "create table Aluno (ID int, Nome char(10)); "
                "insert into ALUNO values (1, 'x'); select * from aluno;"
            )
        self.assertEqual(saida, ["OK", "OK 1", "1|x", "(1 linha)"])

    def test_tipos_dos_valores_na_saida(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (a INT, b CHAR(5));")
            banco.executa("INSERT INTO t VALUES (-3, 'abc');")
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["-3|abc", "(1 linha)"])

    def test_acentos_no_texto(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (nome CHAR(10));")
            banco.executa("INSERT INTO t VALUES ('João');")
        with self.abre() as banco:
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["João", "(1 linha)"])

    def test_char_com_o_tamanho_exato_cabe(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (nome CHAR(3));")
            banco.executa("INSERT INTO t VALUES ('abc');")
            self.assertEqual(banco.executa("SELECT * FROM t;"), ["abc", "(1 linha)"])

    # ---------------- WHERE ----------------

    def test_where_igual(self):
        self.cria_alunos()
        with self.abre() as banco:
            self.assertEqual(
                banco.executa("SELECT * FROM aluno WHERE id = 2;"),
                ["2|20260002|Bruno", "(1 linha)"],
            )
            self.assertEqual(banco.executa("SELECT * FROM aluno WHERE id = 99;"), ["(0 linhas)"])

    def test_where_com_texto(self):
        self.cria_alunos()
        with self.abre() as banco:
            self.assertEqual(
                banco.executa("SELECT * FROM aluno WHERE nome = 'Ana';"),
                ["1|20260001|Ana", "(1 linha)"],
            )

    def test_where_com_todos_os_operadores(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (x INT);")
            for numero in (1, 2, 3):
                banco.executa(f"INSERT INTO t VALUES ({numero});")

            def consulta(condicao):
                return banco.executa(f"SELECT * FROM t WHERE x {condicao};")[:-1]

            self.assertEqual(consulta("= 2"), ["2"])
            self.assertEqual(consulta("<> 2"), ["1", "3"])
            self.assertEqual(consulta("!= 2"), ["1", "3"])
            self.assertEqual(consulta("< 2"), ["1"])
            self.assertEqual(consulta("<= 2"), ["1", "2"])
            self.assertEqual(consulta("> 2"), ["3"])
            self.assertEqual(consulta(">= 2"), ["2", "3"])

    # ---------------- Persistência e catálogo ----------------

    def test_arquivo_novo_tem_cabecalho_e_catalogo(self):
        with self.abre():
            pass
        with open(self.caminho, "rb") as arquivo:
            dados = arquivo.read()
        self.assertEqual(len(dados), 2 * PAGE_SIZE)            # página 0 (cabeçalho) e 1 (catálogo)
        self.assertEqual(struct.unpack_from("<4sHH", dados, 0), (b"MDB1", PAGE_SIZE, 2))
        self.assertEqual(struct.unpack_from("<H", dados, PAGE_SIZE)[0], 0)     # 0 tabelas

    def test_catalogo_fica_na_pagina_1(self):
        self.cria_alunos()
        with open(self.caminho, "rb") as arquivo:
            dados = arquivo.read()

        pagina1 = PAGE_SIZE
        self.assertEqual(struct.unpack_from("<H", dados, pagina1)[0], 1)       # 1 tabela
        nome, n_colunas, primeira_pagina, pagina_indice = struct.unpack_from("<32sBII", dados, pagina1 + 16)
        self.assertEqual(nome.rstrip(b"\0"), b"aluno")
        self.assertEqual(n_colunas, 3)
        self.assertEqual(primeira_pagina, 2)                  # dados começam na página 2
        self.assertEqual(pagina_indice, 3)                    # a primeira coluna é INT: índice na página 3

    def test_catalogo_e_relido_ao_abrir_o_arquivo(self):
        self.cria_alunos()
        with self.abre() as banco:
            tabela = banco.catalogo.busca("aluno")
            self.assertEqual(
                [(c.nome, c.tipo, c.tamanho) for c in tabela.colunas],
                [("id", "INT", 4), ("matricula", "INT", 4), ("nome", "CHAR", 20)],
            )
            self.assertEqual(tabela.primeira_pagina, 2)

    def test_varias_tabelas_ficam_separadas(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE a (x INT); CREATE TABLE b (y CHAR(5));")
            banco.executa("INSERT INTO a VALUES (1); INSERT INTO b VALUES ('oi');")
        with self.abre() as banco:
            self.assertEqual(banco.executa("SELECT * FROM a;"), ["1", "(1 linha)"])
            self.assertEqual(banco.executa("SELECT * FROM b;"), ["oi", "(1 linha)"])

    def test_dados_gravados_mesmo_sem_fechar_o_banco(self):
        # Cada comando que altera dados já grava no disco (sem esperar o fecha())
        banco = self.abre()
        banco.executa(SCRIPT_ALUNOS)
        with DiskStorage(self.caminho) as outro_leitor:
            self.assertGreaterEqual(outro_leitor.n_paginas, 3)
            pagina_dados = outro_leitor.le(2)
        banco.fecha()
        self.assertEqual(struct.unpack_from("<H", pagina_dados, 0)[0], 2)      # 2 linhas na página

    # ---------------- Muitas linhas: a tabela cresce por várias páginas ----------------

    def test_tabela_com_varias_paginas(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (n INT, texto CHAR(200));")
            tabela = banco.catalogo.busca("t")
            por_pagina = tabela.registros_por_pagina
            self.assertEqual(por_pagina, 19)                    # (4096 - 16) // 205 (1 byte de "ativa" + 4 + 200)

            total = por_pagina * 2 + 5                          # 43 linhas = 3 páginas
            for n in range(total):
                banco.executa(f"INSERT INTO t VALUES ({n}, 'linha {n}');")

            saida = banco.executa("SELECT * FROM t;")
            self.assertEqual(saida[-1], f"({total} linhas)")
            self.assertEqual(saida[:-1], [f"{n}|linha {n}" for n in range(total)])   # em ordem

        with self.abre() as banco:
            ultimo = total - 1
            self.assertEqual(
                banco.executa(f"SELECT * FROM t WHERE n = {ultimo};"), [f"{ultimo}|linha {ultimo}", "(1 linha)"]
            )

    def test_funciona_com_cache_de_uma_pagina_so(self):
        with self.abre(capacidade_cache=1, max_chaves_indice=4) as banco:
            banco.executa("CREATE TABLE t (n INT, texto CHAR(200));")
            for n in range(45):
                banco.executa(f"INSERT INTO t VALUES ({n}, 'x');")
            banco.executa("DELETE FROM t WHERE n > 20;")
            banco.executa("UPDATE t SET texto = 'y' WHERE n = 3;")
            self.assertEqual(banco.executa("SELECT * FROM t;")[-1], "(21 linhas)")
            self.assertEqual(banco.executa("SELECT * FROM t WHERE n = 3;"), ["3|y", "(1 linha)"])

    # ---------------- Erros: tudo é conferido ANTES de mexer nos dados ----------------

    def test_tabela_inexistente_e_recusada(self):
        with self.abre() as banco:
            self.assertEqual(banco.executa("SELECT * FROM x;"), ["ERRO: a tabela 'x' não existe"])
            self.assertEqual(
                banco.executa("INSERT INTO x VALUES (1);"), ["ERRO: a tabela 'x' não existe"]
            )

    def test_tabela_inexistente_nao_toca_nos_dados(self):
        self.cria_alunos()
        with self.abre() as banco:
            acessos_antes = banco.cache.hits + banco.cache.misses
            banco.executa("SELECT * FROM x;")
            banco.executa("INSERT INTO x VALUES (1);")
            self.assertEqual(banco.cache.hits + banco.cache.misses, acessos_antes)

    def test_erro_nao_altera_nada(self):
        self.cria_alunos()
        with self.abre() as banco:
            banco.executa("INSERT INTO aluno VALUES (3, 20260003, 7);")       # tipo errado
            banco.executa("INSERT INTO aluno VALUES (3, 20260003);")           # falta valor
            banco.executa("INSERT INTO aluno VALUES (3, 20260003, 'Ca;")       # aspas abertas
            self.assertEqual(banco.executa("SELECT * FROM aluno;")[-1], "(2 linhas)")

    def test_erro_nao_interrompe_os_proximos_comandos(self):
        with self.abre() as banco:
            saida = banco.executa(
                "SELECT * FROM x; CREATE TABLE t (a INT); INSERT INTO t VALUES (1); SELECT * FROM t;"
            )
        self.assertEqual(saida, ["ERRO: a tabela 'x' não existe", "OK", "OK 1", "1", "(1 linha)"])

    def test_create_table_repetida_da_erro(self):
        self.cria_alunos()
        with self.abre() as banco:
            saida = banco.executa("CREATE TABLE aluno (x INT);")
            self.assertEqual(saida, ["ERRO: a tabela 'aluno' já existe"])
            self.assertEqual(banco.executa("SELECT * FROM aluno;")[-1], "(2 linhas)")

    def test_coluna_repetida_da_erro(self):
        with self.abre() as banco:
            saida = banco.executa("CREATE TABLE t (a INT, a INT);")
            self.assertIn("aparece duas vezes", saida[0])
            self.assertFalse(banco.catalogo.existe("t"))

    def test_limites_do_create_table(self):
        with self.abre() as banco:
            colunas = ", ".join(f"c{i} INT" for i in range(MAX_COLUNAS + 1))
            self.assertIn("no máximo", banco.executa(f"CREATE TABLE t ({colunas});")[0])
            self.assertIn("CHAR(n)", banco.executa("CREATE TABLE t (a CHAR(0));")[0])
            self.assertIn("CHAR(n)", banco.executa(f"CREATE TABLE t (a CHAR({MAX_CHAR + 1}));")[0])
            self.assertEqual(banco.executa(f"CREATE TABLE t (a CHAR({MAX_CHAR}));"), ["OK"])
            self.assertIn("passa de", banco.executa(f"CREATE TABLE {'n' * 33} (a INT);")[0])

    def test_limite_de_tabelas(self):
        with self.abre() as banco:
            for i in range(MAX_TABELAS):
                self.assertEqual(banco.executa(f"CREATE TABLE t{i} (a INT);"), ["OK"])
            self.assertIn("máximo", banco.executa("CREATE TABLE sobrou (a INT);")[0])

        with self.abre() as banco:                              # todas continuam lá depois de reabrir
            self.assertEqual(len(banco.catalogo.tabelas), MAX_TABELAS)

    def test_quantidade_de_valores_errada(self):
        self.cria_alunos()
        with self.abre() as banco:
            self.assertEqual(
                banco.executa("INSERT INTO aluno VALUES (1, 2);"),
                ["ERRO: a tabela 'aluno' tem 3 colunas, mas o INSERT trouxe 2 valores"],
            )

    def test_tipo_errado_no_insert(self):
        self.cria_alunos()
        with self.abre() as banco:
            self.assertIn("é INT", banco.executa("INSERT INTO aluno VALUES ('x', 2, 'Ana');")[0])
            self.assertIn("é CHAR(20)", banco.executa("INSERT INTO aluno VALUES (1, 2, 3);")[0])

    def test_int_fora_do_limite(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (x INT);")
            self.assertIn("não cabe em INT", banco.executa("INSERT INTO t VALUES (2147483648);")[0])
            self.assertEqual(banco.executa("INSERT INTO t VALUES (2147483647);"), ["OK 1"])
            self.assertEqual(banco.executa("INSERT INTO t VALUES (-2147483648);"), ["OK 1"])
            self.assertIn("não cabe em INT", banco.executa("INSERT INTO t VALUES (-2147483649);")[0])

    def test_texto_grande_demais_para_o_char(self):
        with self.abre() as banco:
            banco.executa("CREATE TABLE t (nome CHAR(4));")
            self.assertIn("grande demais", banco.executa("INSERT INTO t VALUES ('abcde');")[0])
            # 'João' tem 4 letras, mas 5 bytes em UTF-8: não cabe em CHAR(4)
            self.assertIn("grande demais", banco.executa("INSERT INTO t VALUES ('João');")[0])

    def test_where_com_coluna_inexistente(self):
        self.cria_alunos()
        with self.abre() as banco:
            self.assertEqual(
                banco.executa("SELECT * FROM aluno WHERE idade = 3;"),
                ["ERRO: a coluna 'idade' não existe na tabela 'aluno'"],
            )

    def test_where_com_tipo_errado(self):
        self.cria_alunos()
        with self.abre() as banco:
            self.assertIn("é INT", banco.executa("SELECT * FROM aluno WHERE id = 'a';")[0])
            self.assertIn("é CHAR", banco.executa("SELECT * FROM aluno WHERE nome = 5;")[0])

    def test_erros_do_parser_aparecem_como_erro(self):
        with self.abre() as banco:
            saida = banco.executa("DROP TABLE aluno;")
            self.assertTrue(saida[0].startswith("ERRO: comando desconhecido"))
            self.assertTrue(banco.executa("SELECT * FROM;")[0].startswith("ERRO:"))

    def test_posicao_do_erro_conta_a_partir_do_comando(self):
        with self.abre() as banco:
            saida = banco.executa("SELECT * FROM t;\n\n   DROP TABLE t;")
        self.assertIn("posição 1", saida[1])      # os espaços antes do DROP não contam

    # ---------------- Arquivo inválido ----------------

    def test_arquivo_que_nao_e_banco_da_erro_e_fecha_o_arquivo(self):
        with DiskStorage(self.caminho) as disco:
            disco.aloca()
            disco.aloca()                         # duas páginas de zeros: sem a assinatura MDB1
        with self.assertRaises(ValueError):
            MiniDB(self.caminho)
        os.remove(self.caminho)                   # só funciona se o arquivo foi fechado

    def test_arquivo_incompleto_da_erro(self):
        with DiskStorage(self.caminho) as disco:
            disco.aloca()                         # só a página 0
        with self.assertRaises(ValueError):
            MiniDB(self.caminho)


if __name__ == "__main__":
    unittest.main()
