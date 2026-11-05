"""Testes do M4: parser (confere a ordem das peças e monta a árvore sintática)."""

import unittest

from source import ErroSQL, tokeniza, parseia, CriaTabela, Insere, Seleciona


def parse(texto):
    return parseia(tokeniza(texto))


class TestParser(unittest.TestCase):

    # ---------------- CREATE TABLE ----------------

    def test_create_table(self):
        comando = parse("CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));")
        self.assertIsInstance(comando, CriaTabela)
        self.assertEqual(comando.nome, "aluno")
        self.assertEqual(
            [(c.nome, c.tipo, c.tamanho) for c in comando.colunas],
            [("id", "INT", 4), ("matricula", "INT", 4), ("nome", "CHAR", 20)],
        )

    def test_create_table_com_uma_coluna(self):
        comando = parse("CREATE TABLE t (x INT)")
        self.assertEqual(len(comando.colunas), 1)

    def test_create_table_sem_parenteses_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("CREATE TABLE aluno id INT")
        self.assertIn("'('", str(contexto.exception))

    def test_create_table_sem_fechar_parenteses_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("CREATE TABLE aluno (id INT")
        self.assertIn("o comando terminou", str(contexto.exception))

    def test_tipo_desconhecido_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("CREATE TABLE aluno (id TEXTO)")
        self.assertIn("tipo da coluna", str(contexto.exception))

    def test_char_sem_tamanho_da_erro(self):
        with self.assertRaises(ErroSQL):
            parse("CREATE TABLE aluno (nome CHAR)")
        with self.assertRaises(ErroSQL):
            parse("CREATE TABLE aluno (nome CHAR(x))")

    def test_virgula_sobrando_da_erro(self):
        with self.assertRaises(ErroSQL):
            parse("CREATE TABLE aluno (id INT,)")

    # ---------------- INSERT ----------------

    def test_insert(self):
        comando = parse("INSERT INTO aluno VALUES (1, 20260001, 'Ana');")
        self.assertIsInstance(comando, Insere)
        self.assertEqual(comando.tabela, "aluno")
        self.assertEqual(comando.valores, [1, 20260001, "Ana"])

    def test_insert_com_numero_negativo(self):
        self.assertEqual(parse("INSERT INTO t VALUES (-5)").valores, [-5])

    def test_insert_sem_values_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("INSERT INTO aluno (1, 2)")
        self.assertIn("VALUES", str(contexto.exception))

    def test_insert_com_nome_no_lugar_do_valor_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("INSERT INTO aluno VALUES (1, Ana)")
        self.assertIn("um valor", str(contexto.exception))

    def test_insert_sem_valores_da_erro(self):
        with self.assertRaises(ErroSQL):
            parse("INSERT INTO aluno VALUES ()")

    # ---------------- SELECT ----------------

    def test_select_sem_where(self):
        comando = parse("SELECT * FROM aluno;")
        self.assertIsInstance(comando, Seleciona)
        self.assertEqual(comando.tabela, "aluno")
        self.assertIsNone(comando.onde)

    def test_select_com_where_e_reconhecido(self):
        comando = parse("SELECT * FROM aluno WHERE id = 42;")
        self.assertEqual(comando.onde.coluna, "id")
        self.assertEqual(comando.onde.operador, "=")
        self.assertEqual(comando.onde.valor, 42)

    def test_where_com_todos_os_operadores(self):
        for operador in ("=", "<>", "<", "<=", ">", ">="):
            comando = parse(f"SELECT * FROM t WHERE x {operador} 1")
            self.assertEqual(comando.onde.operador, operador)

    def test_where_com_texto(self):
        comando = parse("SELECT * FROM aluno WHERE nome = 'Ana'")
        self.assertEqual(comando.onde.valor, "Ana")

    def test_where_sem_operador_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("SELECT * FROM aluno WHERE id 42")
        self.assertIn("operador", str(contexto.exception))

    def test_where_sem_valor_da_erro(self):
        with self.assertRaises(ErroSQL):
            parse("SELECT * FROM aluno WHERE id =")

    def test_select_so_aceita_asterisco(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("SELECT id FROM aluno")
        self.assertIn("'*'", str(contexto.exception))

    def test_select_sem_from_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("SELECT * aluno")
        self.assertIn("FROM", str(contexto.exception))

    # ---------------- Erros gerais ----------------

    def test_comando_desconhecido_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("DROP TABLE aluno")
        self.assertIn("comando desconhecido", str(contexto.exception))

    def test_texto_sobrando_no_fim_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("SELECT * FROM aluno; SELECT")
        self.assertIn("sobrou texto", str(contexto.exception))

    def test_ponto_e_virgula_e_opcional(self):
        self.assertIsInstance(parse("SELECT * FROM aluno"), Seleciona)
        self.assertIsInstance(parse("SELECT * FROM aluno;"), Seleciona)

    def test_comando_vazio_da_erro(self):
        with self.assertRaises(ErroSQL):
            parseia([])

    def test_mensagem_de_erro_tem_a_posicao(self):
        with self.assertRaises(ErroSQL) as contexto:
            parse("SELECT * FROM")
        self.assertIn("o comando terminou", str(contexto.exception))
        with self.assertRaises(ErroSQL) as contexto:
            parse("SELECT * FROM 5")
        self.assertIn("posição 15", str(contexto.exception))


if __name__ == "__main__":
    unittest.main()
