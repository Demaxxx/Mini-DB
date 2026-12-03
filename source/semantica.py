"""M4 - Análise semântica (terceiro passo de uma consulta).

O parser já garantiu que o comando está escrito na ordem certa. Agora
conferimos se ele faz SENTIDO para este banco:

    - A tabela existe? (ou, no CREATE, ela ainda NÃO pode existir)
    - A coluna existe?
    - O valor tem o tipo certo para a coluna? (número em INT, texto em CHAR)
    - Cabe? (INT dentro do limite, texto do tamanho do CHAR)

Quem responde sobre tabelas e colunas é o catálogo.
IMPORTANTE: tudo isso é conferido ANTES de mexer nos dados.
"""

from .erros import ErroSQL
from .parser import CriaTabela, Insere, Seleciona, Deleta, Atualiza
from .catalogo import MAX_NOME, MAX_COLUNAS, MAX_CHAR, MAX_TABELAS

INT_MINIMO = -2 ** 31
INT_MAXIMO = 2 ** 31 - 1


def analisa(comando, catalogo):
    """Confere o comando. Se algo estiver errado, dá ErroSQL (e nada é alterado)."""
    if isinstance(comando, CriaTabela):
        _analisa_cria_tabela(comando, catalogo)
    elif isinstance(comando, Insere):
        _analisa_insere(comando, catalogo)
    elif isinstance(comando, Seleciona):
        _analisa_seleciona(comando, catalogo)
    elif isinstance(comando, Deleta):
        _analisa_deleta(comando, catalogo)
    elif isinstance(comando, Atualiza):
        _analisa_atualiza(comando, catalogo)
    else:
        raise ErroSQL("comando desconhecido")


def confere_valor(coluna, valor):
    """Confere se o valor combina com a coluna (tipo e tamanho)."""
    if coluna.tipo == "INT":
        if not isinstance(valor, int):
            raise ErroSQL(f"a coluna '{coluna.nome}' é INT, mas o valor '{valor}' é um texto")
        if valor < INT_MINIMO or valor > INT_MAXIMO:
            raise ErroSQL(
                f"o valor {valor} não cabe em INT (use de {INT_MINIMO} até {INT_MAXIMO})"
            )
    else:
        if not isinstance(valor, str):
            raise ErroSQL(f"a coluna '{coluna.nome}' é CHAR({coluna.tamanho}), mas o valor {valor} é um número")
        if len(valor.encode("utf-8")) > coluna.tamanho:
            raise ErroSQL(
                f"o texto '{valor}' é grande demais para a coluna '{coluna.nome}' "
                f"(CHAR({coluna.tamanho}))"
            )


def _analisa_cria_tabela(comando, catalogo):
    if catalogo.existe(comando.nome):
        raise ErroSQL(f"a tabela '{comando.nome}' já existe")
    if len(catalogo.tabelas) >= MAX_TABELAS:
        raise ErroSQL(f"o banco já tem o máximo de {MAX_TABELAS} tabelas")
    if len(comando.nome.encode("utf-8")) > MAX_NOME:
        raise ErroSQL(f"o nome da tabela passa de {MAX_NOME} caracteres")
    if len(comando.colunas) > MAX_COLUNAS:
        raise ErroSQL(f"uma tabela pode ter no máximo {MAX_COLUNAS} colunas")

    nomes_vistos = set()
    for coluna in comando.colunas:
        if coluna.nome in nomes_vistos:
            raise ErroSQL(f"a coluna '{coluna.nome}' aparece duas vezes")
        nomes_vistos.add(coluna.nome)

        if len(coluna.nome.encode("utf-8")) > MAX_NOME:
            raise ErroSQL(f"o nome da coluna '{coluna.nome}' passa de {MAX_NOME} caracteres")
        if coluna.tipo == "CHAR" and (coluna.tamanho < 1 or coluna.tamanho > MAX_CHAR):
            raise ErroSQL(f"CHAR(n) aceita n de 1 até {MAX_CHAR}, mas recebeu {coluna.tamanho}")


def _analisa_insere(comando, catalogo):
    tabela = catalogo.busca(comando.tabela)     # dá erro se a tabela não existe

    if len(comando.valores) != len(tabela.colunas):
        raise ErroSQL(
            f"a tabela '{tabela.nome}' tem {len(tabela.colunas)} colunas, "
            f"mas o INSERT trouxe {len(comando.valores)} valores"
        )

    for coluna, valor in zip(tabela.colunas, comando.valores):
        confere_valor(coluna, valor)


def _analisa_onde(tabela, onde):
    """Confere o WHERE (se existir): a coluna existe e o valor tem o tipo dela."""
    if onde is None:
        return

    posicao = tabela.posicao_da_coluna(onde.coluna)
    if posicao is None:
        raise ErroSQL(f"a coluna '{onde.coluna}' não existe na tabela '{tabela.nome}'")
    coluna = tabela.colunas[posicao]

    # No WHERE só confere o TIPO (o texto pode ser maior que o CHAR: só não vai achar nada)
    if coluna.tipo == "INT" and not isinstance(onde.valor, int):
        raise ErroSQL(f"a coluna '{coluna.nome}' é INT, mas o valor '{onde.valor}' é um texto")
    if coluna.tipo == "CHAR" and not isinstance(onde.valor, str):
        raise ErroSQL(f"a coluna '{coluna.nome}' é CHAR({coluna.tamanho}), mas o valor {onde.valor} é um número")


def _analisa_seleciona(comando, catalogo):
    tabela = catalogo.busca(comando.tabela)
    _analisa_onde(tabela, comando.onde)


def _analisa_deleta(comando, catalogo):
    tabela = catalogo.busca(comando.tabela)
    _analisa_onde(tabela, comando.onde)


def _analisa_atualiza(comando, catalogo):
    tabela = catalogo.busca(comando.tabela)

    colunas_vistas = set()
    for atribuicao in comando.atribuicoes:
        posicao = tabela.posicao_da_coluna(atribuicao.coluna)
        if posicao is None:
            raise ErroSQL(f"a coluna '{atribuicao.coluna}' não existe na tabela '{tabela.nome}'")
        if atribuicao.coluna in colunas_vistas:
            raise ErroSQL(f"a coluna '{atribuicao.coluna}' aparece duas vezes no SET")
        colunas_vistas.add(atribuicao.coluna)

        # O novo valor precisa ter o tipo da coluna e caber nela (igual ao INSERT)
        confere_valor(tabela.colunas[posicao], atribuicao.valor)

    _analisa_onde(tabela, comando.onde)
