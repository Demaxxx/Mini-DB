"""M4 - Tokenizador (primeiro passo de uma consulta).

O tokenizador quebra o texto do comando em pedacinhos chamados TOKENS:

    INSERT INTO aluno VALUES (1, 'Ana');

    INSERT(palavra) INTO(palavra) aluno(nome) VALUES(palavra) ((símbolo)
    1(número) ,(símbolo) 'Ana'(texto) )(símbolo) ;(símbolo)

Ele ainda NÃO sabe se o comando faz sentido. Só separa as peças.
Quem confere a ordem das peças é o parser (parser.py).
"""

from .erros import ErroSQL

# Tipos de token
PALAVRA = "PALAVRA"      # palavra reservada do SQL: SELECT, FROM, INT...
NOME = "NOME"            # nome de tabela ou coluna: aluno, id, matricula
NUMERO = "NUMERO"        # número inteiro: 42, -7
TEXTO = "TEXTO"          # texto entre aspas: 'Ana'
SIMBOLO = "SIMBOLO"      # pontuação e operadores: ( ) , ; * = < > <= >= <>

PALAVRAS_RESERVADAS = {
    "CREATE", "TABLE", "INSERT", "INTO", "VALUES",
    "SELECT", "FROM", "WHERE", "INT", "CHAR",
    "DELETE", "UPDATE", "SET",
}

SIMBOLOS_DUPLOS = ("<=", ">=", "<>", "!=")
SIMBOLOS_SIMPLES = "(),;*=<>"
DIGITOS = "0123456789"


class Token:
    """Uma peça do comando: tipo, valor e posição no texto (começando em 1)."""

    def __init__(self, tipo, valor, posicao):
        self.tipo = tipo
        self.valor = valor
        self.posicao = posicao

    def __repr__(self):
        return f"Token({self.tipo}, {self.valor!r}, pos={self.posicao})"

    def descricao(self):
        """Como mostrar esse token numa mensagem de erro."""
        if self.tipo == TEXTO:
            return f"'{self.valor}'"
        return str(self.valor)


def tokeniza(texto):
    """Transforma o texto em uma lista de Token. Dá ErroSQL se achar algo inválido."""
    tokens = []
    i = 0
    tamanho = len(texto)

    while i < tamanho:
        c = texto[i]
        posicao = i + 1          # posição para mostrar ao usuário (começa em 1)

        # Espaços e quebras de linha: ignora
        if c.isspace():
            i += 1

        # Comentário: "--" até o fim da linha
        elif texto.startswith("--", i):
            while i < tamanho and texto[i] != "\n":
                i += 1

        # Palavra reservada ou nome: começa com letra ou "_"
        elif c.isalpha() or c == "_":
            inicio = i
            while i < tamanho and (texto[i].isalnum() or texto[i] == "_"):
                i += 1
            palavra = texto[inicio:i]
            if palavra.upper() in PALAVRAS_RESERVADAS:
                tokens.append(Token(PALAVRA, palavra.upper(), posicao))
            else:
                # Nomes não diferenciam maiúsculas de minúsculas: guardamos em minúsculo
                tokens.append(Token(NOME, palavra.lower(), posicao))

        # Número: dígitos (com "-" na frente se for negativo)
        elif c in DIGITOS or (c == "-" and i + 1 < tamanho and texto[i + 1] in DIGITOS):
            inicio = i
            i += 1
            while i < tamanho and texto[i] in DIGITOS:
                i += 1
            # "12abc" não é número nem nome: é um erro
            if i < tamanho and (texto[i].isalpha() or texto[i] == "_"):
                while i < tamanho and (texto[i].isalnum() or texto[i] == "_"):
                    i += 1
                raise ErroSQL(f"número inválido '{texto[inicio:i]}' na posição {posicao}")
            tokens.append(Token(NUMERO, int(texto[inicio:i]), posicao))

        # Texto entre aspas simples ou duplas
        elif c == "'" or c == '"':
            aspas = c
            i += 1
            conteudo = ""
            fechou = False
            while i < tamanho and texto[i] != "\n":
                if texto[i] == aspas:
                    # Duas aspas seguidas ('') significam UMA aspa dentro do texto
                    if i + 1 < tamanho and texto[i + 1] == aspas:
                        conteudo += aspas
                        i += 2
                        continue
                    fechou = True
                    i += 1
                    break
                conteudo += texto[i]
                i += 1
            if not fechou:
                raise ErroSQL(
                    f"aspas não fechadas: o texto que começa na posição {posicao} "
                    f"não tem {aspas} no final"
                )
            tokens.append(Token(TEXTO, conteudo, posicao))

        # Símbolos de duas letras (<=, >=, <>, !=) e de uma letra
        elif texto[i:i + 2] in SIMBOLOS_DUPLOS:
            simbolo = texto[i:i + 2]
            if simbolo == "!=":
                simbolo = "<>"       # "!=" e "<>" querem dizer a mesma coisa
            tokens.append(Token(SIMBOLO, simbolo, posicao))
            i += 2

        elif c in SIMBOLOS_SIMPLES:
            tokens.append(Token(SIMBOLO, c, posicao))
            i += 1

        else:
            raise ErroSQL(f"caractere inesperado '{c}' na posição {posicao}")

    return tokens


def divide_em_comandos(texto):
    """Separa o texto em comandos, cortando em cada ";" (que não esteja entre aspas).

    Devolve (comandos_completos, resto):
    - comandos_completos: lista de textos, cada um terminando em ";"
    - resto: o que sobrou depois do último ";" (um comando ainda sem ";")
    """
    comandos = []
    inicio = 0
    aspas = None        # guarda qual aspa está aberta (ou None)
    i = 0

    while i < len(texto):
        c = texto[i]
        if aspas:
            # Dentro de um texto: só sai quando acha a aspa de fechar (ou acaba a linha)
            if c == aspas or c == "\n":
                aspas = None
        elif texto.startswith("--", i):
            # Comentário: pula até o fim da linha (um ";" aqui dentro não conta)
            while i < len(texto) and texto[i] != "\n":
                i += 1
            continue
        elif c == "'" or c == '"':
            aspas = c
        elif c == ";":
            comandos.append(texto[inicio:i + 1])
            inicio = i + 1
        i += 1

    return comandos, texto[inicio:]
