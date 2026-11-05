"""Erro usado em tudo que dá errado com um comando SQL.

Quando algo está errado no comando (palavra desconhecida, tabela que não
existe, valor do tipo errado...), o código "levanta" um ErroSQL com uma
mensagem clara. O programa principal mostra a mensagem e continua.
"""


class ErroSQL(Exception):
    pass
