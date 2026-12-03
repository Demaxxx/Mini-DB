"""M4 - Parser (segundo passo de uma consulta).

O parser recebe a lista de tokens e confere se a ORDEM deles faz sentido,
seguindo a "gramática" dos três comandos que o MiniDB entende:

    CREATE TABLE nome ( coluna tipo , coluna tipo , ... )
    INSERT INTO nome VALUES ( valor , valor , ... )
    SELECT * FROM nome [ WHERE coluna operador valor ]
    DELETE FROM nome [ WHERE coluna operador valor ]
    UPDATE nome SET coluna = valor [ , coluna = valor ... ] [ WHERE coluna operador valor ]

(o ";" no final é opcional no fim do texto)

Se estiver tudo certo, ele monta a ÁRVORE SINTÁTICA: um objeto que guarda
o que o comando quer fazer, já separado em partes:

    CriaTabela(nome, colunas)
    Insere(tabela, valores)
    Seleciona(tabela, onde)         # onde é uma Condicao ou None
    Deleta(tabela, onde)
    Atualiza(tabela, atribuicoes, onde)
"""

from .erros import ErroSQL
from .tokenizador import PALAVRA, NOME, NUMERO, TEXTO, SIMBOLO
from .catalogo import Coluna, TAMANHO_INT

OPERADORES = ("=", "<>", "<", "<=", ">", ">=")


# ----------------------------------------------------------------------
# A árvore sintática: um objeto para cada tipo de comando
# ----------------------------------------------------------------------

class CriaTabela:
    def __init__(self, nome, colunas):
        self.nome = nome
        self.colunas = colunas      # lista de Coluna

    def __repr__(self):
        return f"CriaTabela({self.nome}, {self.colunas})"


class Insere:
    def __init__(self, tabela, valores):
        self.tabela = tabela
        self.valores = valores      # lista de int e/ou str

    def __repr__(self):
        return f"Insere({self.tabela}, {self.valores})"


class Condicao:
    """A parte do WHERE: coluna, operador e valor. Ex.: id = 42"""

    def __init__(self, coluna, operador, valor):
        self.coluna = coluna
        self.operador = operador
        self.valor = valor

    def __repr__(self):
        return f"Condicao({self.coluna} {self.operador} {self.valor!r})"


class Seleciona:
    def __init__(self, tabela, onde):
        self.tabela = tabela
        self.onde = onde            # Condicao, ou None se não tem WHERE

    def __repr__(self):
        return f"Seleciona({self.tabela}, onde={self.onde})"


class Deleta:
    def __init__(self, tabela, onde):
        self.tabela = tabela
        self.onde = onde            # Condicao, ou None (sem WHERE apaga todas as linhas)

    def __repr__(self):
        return f"Deleta({self.tabela}, onde={self.onde})"


class Atribuicao:
    """A parte do SET: coluna = valor. Ex.: nome = 'Ana'"""

    def __init__(self, coluna, valor):
        self.coluna = coluna
        self.valor = valor

    def __repr__(self):
        return f"Atribuicao({self.coluna} = {self.valor!r})"


class Atualiza:
    def __init__(self, tabela, atribuicoes, onde):
        self.tabela = tabela
        self.atribuicoes = atribuicoes      # lista de Atribuicao
        self.onde = onde                    # Condicao, ou None (sem WHERE muda todas as linhas)

    def __repr__(self):
        return f"Atualiza({self.tabela}, {self.atribuicoes}, onde={self.onde})"


# ----------------------------------------------------------------------
# O parser
# ----------------------------------------------------------------------

class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0                # qual token estamos olhando agora

    # ---- funções auxiliares ----

    def _atual(self):
        """O token atual (ou None se o comando já acabou)."""
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def _erro_esperava(self, esperado):
        token = self._atual()
        if token is None:
            raise ErroSQL(f"esperava {esperado}, mas o comando terminou")
        raise ErroSQL(
            f"esperava {esperado}, mas encontrei '{token.descricao()}' "
            f"na posição {token.posicao}"
        )

    def _espera_palavra(self, palavra):
        token = self._atual()
        if token is None or token.tipo != PALAVRA or token.valor != palavra:
            self._erro_esperava(palavra)
        self.pos += 1

    def _espera_simbolo(self, simbolo):
        token = self._atual()
        if token is None or token.tipo != SIMBOLO or token.valor != simbolo:
            self._erro_esperava(f"'{simbolo}'")
        self.pos += 1

    def _espera_nome(self, o_que):
        token = self._atual()
        if token is None or token.tipo != NOME:
            self._erro_esperava(o_que)
        self.pos += 1
        return token.valor

    def _espera_valor(self):
        """Um valor é um número ou um texto entre aspas."""
        token = self._atual()
        if token is None or token.tipo not in (NUMERO, TEXTO):
            self._erro_esperava("um valor (número ou texto entre aspas)")
        self.pos += 1
        return token.valor

    # ---- um método para cada comando ----

    def comando(self):
        token = self._atual()
        if token is None:
            raise ErroSQL("comando vazio")

        if token.tipo == PALAVRA and token.valor == "CREATE":
            resultado = self._cria_tabela()
        elif token.tipo == PALAVRA and token.valor == "INSERT":
            resultado = self._insere()
        elif token.tipo == PALAVRA and token.valor == "SELECT":
            resultado = self._seleciona()
        elif token.tipo == PALAVRA and token.valor == "DELETE":
            resultado = self._deleta()
        elif token.tipo == PALAVRA and token.valor == "UPDATE":
            resultado = self._atualiza()
        else:
            raise ErroSQL(
                f"comando desconhecido '{token.descricao()}' na posição {token.posicao}. "
                "Use CREATE TABLE, INSERT, SELECT, UPDATE ou DELETE"
            )

        # O ";" no final é opcional, mas depois dele não pode vir mais nada
        atual = self._atual()
        if atual is not None and atual.tipo == SIMBOLO and atual.valor == ";":
            self.pos += 1
            atual = self._atual()
        if atual is not None:
            raise ErroSQL(
                f"sobrou texto depois do fim do comando: '{atual.descricao()}' "
                f"na posição {atual.posicao}"
            )
        return resultado

    def _cria_tabela(self):
        # CREATE TABLE nome ( coluna tipo , coluna tipo )
        self._espera_palavra("CREATE")
        self._espera_palavra("TABLE")
        nome = self._espera_nome("o nome da tabela")
        self._espera_simbolo("(")

        colunas = [self._coluna()]
        while self._proximo_e_virgula():
            colunas.append(self._coluna())

        self._espera_simbolo(")")
        return CriaTabela(nome, colunas)

    def _proximo_e_virgula(self):
        token = self._atual()
        if token is not None and token.tipo == SIMBOLO and token.valor == ",":
            self.pos += 1
            return True
        return False

    def _coluna(self):
        # nome tipo      onde tipo é  INT  ou  CHAR(n)
        nome = self._espera_nome("o nome da coluna")
        token = self._atual()

        if token is not None and token.tipo == PALAVRA and token.valor == "INT":
            self.pos += 1
            return Coluna(nome, "INT", TAMANHO_INT)

        if token is not None and token.tipo == PALAVRA and token.valor == "CHAR":
            self.pos += 1
            self._espera_simbolo("(")
            tamanho = self._atual()
            if tamanho is None or tamanho.tipo != NUMERO:
                self._erro_esperava("o tamanho do CHAR (um número)")
            self.pos += 1
            self._espera_simbolo(")")
            return Coluna(nome, "CHAR", tamanho.valor)

        self._erro_esperava("o tipo da coluna (INT ou CHAR(n))")

    def _insere(self):
        # INSERT INTO nome VALUES ( valor , valor )
        self._espera_palavra("INSERT")
        self._espera_palavra("INTO")
        tabela = self._espera_nome("o nome da tabela")
        self._espera_palavra("VALUES")
        self._espera_simbolo("(")

        valores = [self._espera_valor()]
        while self._proximo_e_virgula():
            valores.append(self._espera_valor())

        self._espera_simbolo(")")
        return Insere(tabela, valores)

    def _seleciona(self):
        # SELECT * FROM nome [ WHERE coluna operador valor ]
        self._espera_palavra("SELECT")
        self._espera_simbolo("*")
        self._espera_palavra("FROM")
        tabela = self._espera_nome("o nome da tabela")

        return Seleciona(tabela, self._onde())

    def _deleta(self):
        # DELETE FROM nome [ WHERE coluna operador valor ]
        self._espera_palavra("DELETE")
        self._espera_palavra("FROM")
        tabela = self._espera_nome("o nome da tabela")
        return Deleta(tabela, self._onde())

    def _atualiza(self):
        # UPDATE nome SET coluna = valor , coluna = valor [ WHERE coluna operador valor ]
        self._espera_palavra("UPDATE")
        tabela = self._espera_nome("o nome da tabela")
        self._espera_palavra("SET")

        atribuicoes = [self._atribuicao()]
        while self._proximo_e_virgula():
            atribuicoes.append(self._atribuicao())

        return Atualiza(tabela, atribuicoes, self._onde())

    def _atribuicao(self):
        # coluna = valor
        coluna = self._espera_nome("o nome da coluna")
        self._espera_simbolo("=")
        return Atribuicao(coluna, self._espera_valor())

    def _onde(self):
        """Lê a parte "WHERE coluna operador valor", se ela existir. Devolve Condicao ou None."""
        token = self._atual()
        if token is None or token.tipo != PALAVRA or token.valor != "WHERE":
            return None

        self.pos += 1
        coluna = self._espera_nome("o nome da coluna")

        operador = self._atual()
        if operador is None or operador.tipo != SIMBOLO or operador.valor not in OPERADORES:
            self._erro_esperava("um operador (=, <>, <, <=, > ou >=)")
        self.pos += 1

        valor = self._espera_valor()
        return Condicao(coluna, operador.valor, valor)


def parseia(tokens):
    """Confere os tokens de UM comando e devolve a árvore sintática dele."""
    return Parser(tokens).comando()
