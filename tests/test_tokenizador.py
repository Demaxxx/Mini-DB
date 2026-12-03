"""Testes do M4: tokenizador (quebra o texto em peças)."""

import unittest

from source import ErroSQL, tokeniza, divide_em_comandos
from source.tokenizador import PALAVRA, NOME, NUMERO, TEXTO, SIMBOLO


def tipos_e_valores(texto):
    """Atalho: devolve só (tipo, valor) de cada token."""
    return [(t.tipo, t.valor) for t in tokeniza(texto)]


class TestTokenizador(unittest.TestCase):

    def test_comando_completo(self):
        self.assertEqual(
            tipos_e_valores("INSERT INTO aluno VALUES (1, 'Ana');"),
            [
                (PALAVRA, "INSERT"), (PALAVRA, "INTO"), (NOME, "aluno"),
                (PALAVRA, "VALUES"), (SIMBOLO, "("), (NUMERO, 1), (SIMBOLO, ","),
                (TEXTO, "Ana"), (SIMBOLO, ")"), (SIMBOLO, ";"),
            ],
        )

    def test_palavras_reservadas_nao_diferenciam_maiusculas(self):
        self.assertEqual(tipos_e_valores("select"), [(PALAVRA, "SELECT")])
        self.assertEqual(tipos_e_valores("SeLeCt"), [(PALAVRA, "SELECT")])

    def test_palavras_do_delete_e_do_update(self):
        self.assertEqual(
            tipos_e_valores("delete update Set"),
            [(PALAVRA, "DELETE"), (PALAVRA, "UPDATE"), (PALAVRA, "SET")],
        )

    def test_nomes_viram_minusculos(self):
        self.assertEqual(tipos_e_valores("Aluno"), [(NOME, "aluno")])
        self.assertEqual(tipos_e_valores("nome_2"), [(NOME, "nome_2")])

    def test_numeros(self):
        self.assertEqual(tipos_e_valores("42"), [(NUMERO, 42)])
        self.assertEqual(tipos_e_valores("-7"), [(NUMERO, -7)])
        self.assertEqual(tipos_e_valores("0"), [(NUMERO, 0)])

    def test_numero_colado_em_letras_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            tokeniza("12abc")
        self.assertIn("12abc", str(contexto.exception))

    def test_texto_entre_aspas_simples_e_duplas(self):
        self.assertEqual(tipos_e_valores("'Ana Maria'"), [(TEXTO, "Ana Maria")])
        self.assertEqual(tipos_e_valores('"Bruno"'), [(TEXTO, "Bruno")])

    def test_texto_pode_ter_palavras_e_simbolos_dentro(self):
        self.assertEqual(tipos_e_valores("'SELECT * ; (x)'"), [(TEXTO, "SELECT * ; (x)")])

    def test_duas_aspas_seguidas_viram_uma(self):
        self.assertEqual(tipos_e_valores("'it''s'"), [(TEXTO, "it's")])

    def test_texto_vazio(self):
        self.assertEqual(tipos_e_valores("''"), [(TEXTO, "")])

    def test_aspas_nao_fechadas_da_erro_claro(self):
        with self.assertRaises(ErroSQL) as contexto:
            tokeniza("INSERT INTO aluno VALUES (1, 'Ana);")
        mensagem = str(contexto.exception)
        self.assertIn("aspas não fechadas", mensagem)
        self.assertIn("posição 30", mensagem)       # onde a aspa foi aberta

    def test_aspas_duplas_nao_fechadas_tambem_dao_erro(self):
        with self.assertRaises(ErroSQL):
            tokeniza('SELECT "abc')

    def test_simbolos(self):
        self.assertEqual(
            [v for _, v in tipos_e_valores("( ) , ; * = < > <= >= <>")],
            ["(", ")", ",", ";", "*", "=", "<", ">", "<=", ">=", "<>"],
        )

    def test_diferente_pode_ser_escrito_com_exclamacao(self):
        self.assertEqual(tipos_e_valores("!="), [(SIMBOLO, "<>")])

    def test_caractere_estranho_da_erro(self):
        with self.assertRaises(ErroSQL) as contexto:
            tokeniza("SELECT @ FROM aluno")
        self.assertIn("'@'", str(contexto.exception))
        self.assertIn("posição 8", str(contexto.exception))

    def test_comentarios_sao_ignorados(self):
        texto = "-- isto é um comentário\nSELECT -- outro\n*"
        self.assertEqual(tipos_e_valores(texto), [(PALAVRA, "SELECT"), (SIMBOLO, "*")])

    def test_texto_vazio_nao_gera_tokens(self):
        self.assertEqual(tokeniza(""), [])
        self.assertEqual(tokeniza("   \n\t "), [])

    def test_posicao_do_token(self):
        tokens = tokeniza("SELECT  *")
        self.assertEqual([t.posicao for t in tokens], [1, 9])


class TestDivideEmComandos(unittest.TestCase):

    def test_divide_em_cada_ponto_e_virgula(self):
        completos, resto = divide_em_comandos("SELECT * FROM a; SELECT * FROM b;")
        self.assertEqual(completos, ["SELECT * FROM a;", " SELECT * FROM b;"])
        self.assertEqual(resto, "")

    def test_o_que_sobra_depois_do_ultimo_ponto_e_virgula_e_o_resto(self):
        completos, resto = divide_em_comandos("SELECT * FROM a; SELECT *")
        self.assertEqual(completos, ["SELECT * FROM a;"])
        self.assertEqual(resto, " SELECT *")

    def test_ponto_e_virgula_dentro_de_texto_nao_divide(self):
        completos, resto = divide_em_comandos("INSERT INTO t VALUES ('a;b');")
        self.assertEqual(completos, ["INSERT INTO t VALUES ('a;b');"])
        self.assertEqual(resto, "")

    def test_ponto_e_virgula_em_comentario_nao_divide(self):
        completos, resto = divide_em_comandos("-- fim; ainda não\nSELECT * FROM a;")
        self.assertEqual(len(completos), 1)
        self.assertTrue(completos[0].endswith("SELECT * FROM a;"))

    def test_comando_em_varias_linhas(self):
        completos, _ = divide_em_comandos("CREATE TABLE a (\n  id INT,\n  nome CHAR(5)\n);")
        self.assertEqual(len(completos), 1)

    def test_sem_nada_devolve_tudo_vazio(self):
        self.assertEqual(divide_em_comandos(""), ([], ""))


if __name__ == "__main__":
    unittest.main()
