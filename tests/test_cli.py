"""Testes do M4: o programa minidb.py rodando de verdade (cada execução é um processo novo)."""

import os
import subprocess
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MINIDB = os.path.join(RAIZ, "minidb.py")


def roda(argumentos, entrada=None):
    """Roda 'python minidb.py ...' e devolve o resultado (saída, erros e código de retorno)."""
    ambiente = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, MINIDB] + argumentos,
        input=entrada, capture_output=True, text=True, encoding="utf-8",
        env=ambiente, cwd=RAIZ,
    )


class TestProgramaMinidb(unittest.TestCase):

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.banco = os.path.join(self.pasta.name, "dados.db")

    def tearDown(self):
        self.pasta.cleanup()

    def test_meta_do_m4_com_dois_processos(self):
        # Processo 1: cria a tabela e insere (o texto entra pela entrada padrão, como em "< arquivo.sql")
        primeiro = roda([self.banco], (
            "CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));\n"
            "INSERT INTO aluno VALUES (1, 20260001, 'Ana');\n"
            "INSERT INTO aluno VALUES (2, 20260002, 'Bruno');\n"
        ))
        self.assertEqual(primeiro.returncode, 0)
        self.assertEqual(primeiro.stdout.split(), ["OK", "OK", "1", "OK", "1"])

        # Processo 2 (outro processo): as mesmas linhas voltam
        segundo = roda([self.banco], "SELECT * FROM aluno;\n")
        self.assertEqual(segundo.returncode, 0)
        self.assertEqual(
            segundo.stdout.splitlines(),
            ["1|20260001|Ana", "2|20260002|Bruno", "(2 linhas)"],
        )

    def test_comandos_vindos_de_um_arquivo_sql(self):
        arquivo_sql = os.path.join(self.pasta.name, "consultas.sql")
        with open(arquivo_sql, "w", encoding="utf-8") as arquivo:
            arquivo.write("-- comentário\nCREATE TABLE t (x INT);\nINSERT INTO t VALUES (7);\nSELECT * FROM t;\n")

        resultado = roda([self.banco, arquivo_sql])
        self.assertEqual(resultado.returncode, 0)
        self.assertEqual(resultado.stdout.splitlines(), ["OK", "OK 1", "7", "(1 linha)"])

    def test_comando_em_varias_linhas_e_ultimo_sem_ponto_e_virgula(self):
        resultado = roda([self.banco], "CREATE TABLE t (\n  x INT,\n  y CHAR(3)\n);\nINSERT INTO t VALUES (1, 'a')")
        self.assertEqual(resultado.stdout.splitlines(), ["OK", "OK 1"])

    def test_erro_aparece_e_os_proximos_comandos_rodam(self):
        resultado = roda([self.banco], "SELECT * FROM x;\nCREATE TABLE t (a INT);\n")
        self.assertEqual(
            resultado.stdout.splitlines(),
            ["ERRO: a tabela 'x' não existe", "OK"],
        )
        self.assertEqual(resultado.returncode, 0)

    def test_acentos_passam_pela_entrada_e_pela_saida(self):
        roda([self.banco], "CREATE TABLE t (nome CHAR(10)); INSERT INTO t VALUES ('João');")
        resultado = roda([self.banco], "SELECT * FROM t;")
        self.assertEqual(resultado.stdout.splitlines(), ["João", "(1 linha)"])

    def test_delete_e_update_em_processos_diferentes(self):
        roda([self.banco], (
            "CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));\n"
            "INSERT INTO aluno VALUES (1, 20260001, 'Ana');\n"
            "INSERT INTO aluno VALUES (2, 20260002, 'Bruno');\n"
            "INSERT INTO aluno VALUES (3, 20260003, 'Carla');\n"
        ))

        segundo = roda([self.banco], (
            "UPDATE aluno SET nome = 'Ana Maria' WHERE id = 1;\n"
            "DELETE FROM aluno WHERE id = 2;\n"
        ))
        self.assertEqual(segundo.stdout.splitlines(), ["OK 1", "OK 1"])

        terceiro = roda([self.banco], "SELECT * FROM aluno;\n")
        self.assertEqual(
            terceiro.stdout.splitlines(),
            ["1|20260001|Ana Maria", "3|20260003|Carla", "(2 linhas)"],
        )

    def test_arquivo_sql_de_exemplo_do_delete_e_update(self):
        resultado = roda([self.banco, os.path.join(RAIZ, "delete_update.sql")])
        self.assertEqual(resultado.returncode, 0)
        linhas = resultado.stdout.splitlines()
        self.assertEqual(linhas[-1], "(0 linhas)")
        self.assertIn("1|20260001|Ana Maria", linhas)

    def test_sem_argumentos_mostra_como_usar(self):
        resultado = roda([])
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("Uso:", resultado.stdout)

    def test_arquivo_que_nao_e_banco_da_erro(self):
        with open(self.banco, "wb") as arquivo:
            arquivo.write(bytes(8192))              # duas páginas de zeros
        resultado = roda([self.banco], "SELECT * FROM t;")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("ERRO:", resultado.stderr)

    def test_arquivo_sql_que_nao_existe_da_erro(self):
        resultado = roda([self.banco, os.path.join(self.pasta.name, "nao_existe.sql")])
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("ERRO:", resultado.stderr)


if __name__ == "__main__":
    unittest.main()
