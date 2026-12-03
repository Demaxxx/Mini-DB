"""M4 - Executor: junta todos os passos e roda os comandos SQL.

O caminho de um comando:

    texto -> tokenizador -> parser -> análise semântica -> execução
              (peças)       (ordem)    (faz sentido?)      (um "if" por comando)

Comandos: CREATE TABLE, INSERT, SELECT *, UPDATE e DELETE.

Arquivo do banco (páginas de 4096 bytes):
    página 0 -> cabeçalho do arquivo (assinatura "MDB1", tamanho da página, versão)
    página 1 -> catálogo (lista de tabelas)
    página 2 em diante -> dados das tabelas e nós dos índices (árvores B+)

Índice: se a primeira coluna da tabela é INT, existe uma árvore B+ que diz em que
(página, slot) está a linha de cada valor dessa coluna. Ela é usada para achar a
linha num "WHERE primeira_coluna = valor" e é mantida em dia por INSERT, UPDATE e
DELETE (o DELETE é quem faz a árvore redistribuir e fundir nós).
"""

import struct

from .erros import ErroSQL
from .storage import PAGE_SIZE, DiskStorage
from .cache import BufferPool
from .tokenizador import tokeniza, divide_em_comandos, SIMBOLO
from .parser import parseia, CriaTabela, Insere, Seleciona, Deleta, Atualiza
from .btree import MAX_CHAVES
from .catalogo import Catalogo, PAGINA_CATALOGO
from .semantica import analisa, INT_MINIMO, INT_MAXIMO
from .tabela import (
    chave_do_indice, insere_linha, le_linha, le_linhas_com_posicao,
    atualiza_linha, remove_linha,
)

MAGICO_BANCO = b"MDB1"
FORMATO_CABECALHO_ARQUIVO = "<4sHH"     # assinatura, tamanho da página, versão
VERSAO = 2            # versão 2: linhas com byte de "ativa" e tabelas com índice


class MiniDB:
    """Um banco de dados MiniDB guardado em um arquivo."""

    def __init__(self, caminho, capacidade_cache=8, max_chaves_indice=MAX_CHAVES):
        """`max_chaves_indice` é o tamanho dos nós dos índices NOVOS. O padrão é o maior possível;
        valores pequenos (ex.: 4) fazem a árvore dividir e fundir nós com poucas linhas."""
        self.disco = DiskStorage(caminho)
        self.cache = BufferPool(self.disco, capacidade=capacidade_cache)

        try:
            if self.disco.n_paginas == 0:
                self._cria_arquivo_novo()
            else:
                self._confere_arquivo_existente()
            self.catalogo = Catalogo(self.cache, max_chaves_indice)    # relê a lista de tabelas da página 1
        except Exception:
            self.disco.fecha()                         # não deixa o arquivo aberto se deu erro
            raise

    # ------------------------------------------------------------------
    # Preparar o arquivo
    # ------------------------------------------------------------------

    def _cria_arquivo_novo(self):
        self.cache.nova_pagina()          # página 0: cabeçalho do arquivo
        self.cache.nova_pagina()          # página 1: catálogo (começa vazio, só zeros)

        cabecalho = bytearray(PAGE_SIZE)
        struct.pack_into(FORMATO_CABECALHO_ARQUIVO, cabecalho, 0, MAGICO_BANCO, PAGE_SIZE, VERSAO)
        self.cache.write_page(0, cabecalho)
        self.cache.flush()

    def _confere_arquivo_existente(self):
        if self.disco.n_paginas < 2:
            raise ValueError("Este arquivo não é um banco MiniDB válido (está incompleto)")

        pagina = self.cache.get_page(0)
        magico, tamanho_pagina, versao = struct.unpack_from(FORMATO_CABECALHO_ARQUIVO, pagina, 0)
        if magico != MAGICO_BANCO:
            raise ValueError("Este arquivo não é um banco MiniDB (assinatura MDB1 não encontrada)")
        if tamanho_pagina != PAGE_SIZE:
            raise ValueError(f"Tamanho de página {tamanho_pagina} não é suportado (esperado {PAGE_SIZE})")
        if versao != VERSAO:
            raise ValueError(
                f"Este banco foi criado por outra versão do MiniDB (versão {versao}, esta é a {VERSAO}). "
                "Crie um banco novo."
            )

    # ------------------------------------------------------------------
    # Rodar comandos
    # ------------------------------------------------------------------

    def executa(self, texto):
        """Roda um ou mais comandos SQL e devolve as linhas de saída (lista de textos).

        Se um comando der erro, a saída traz "ERRO: ..." e os outros continuam.
        """
        saida = []

        comandos, resto = divide_em_comandos(texto)
        if resto.strip():
            comandos.append(resto)           # último comando, sem ";" no final

        for comando in comandos:
            try:
                saida.extend(self._executa_um(comando))
            except ErroSQL as erro:
                saida.append(f"ERRO: {erro}")

        return saida

    def _executa_um(self, texto):
        # 1. Tokenizador
        tokens = tokeniza(texto.strip())     # strip: as posições contam a partir da 1ª palavra
        if not tokens or (len(tokens) == 1 and tokens[0].tipo == SIMBOLO and tokens[0].valor == ";"):
            return []                        # só espaços, comentário ou ";" sozinho

        # 2. Parser
        comando = parseia(tokens)

        # 3. Análise semântica (antes de tocar nos dados!)
        analisa(comando, self.catalogo)

        # 4. Execução: um "if" por tipo de comando
        if isinstance(comando, CriaTabela):
            self.catalogo.cria_tabela(comando.nome, comando.colunas)
            self.cache.flush()               # grava no disco já
            return ["OK"]

        if isinstance(comando, Insere):
            return self._executa_insert(comando)

        if isinstance(comando, Seleciona):
            return self._executa_select(comando)

        if isinstance(comando, Atualiza):
            return self._executa_update(comando)

        if isinstance(comando, Deleta):
            return self._executa_delete(comando)

        raise ErroSQL("comando desconhecido")

    # ------------------------------------------------------------------
    # Achar as linhas (usa o índice quando dá)
    # ------------------------------------------------------------------

    def _acha_linhas(self, tabela, onde):
        """Devolve [(página, slot, valores), ...] das linhas que passam no WHERE."""
        # "WHERE primeira_coluna = valor" numa tabela com índice: a árvore B+ vai direto na linha
        if (onde is not None and tabela.arvore is not None
                and onde.operador == "=" and onde.coluna == tabela.colunas[0].nome):
            if onde.valor < INT_MINIMO or onde.valor > INT_MAXIMO:
                return []                                        # esse INT não existe em lugar nenhum
            local = tabela.arvore.buscar(chave_do_indice(onde.valor))
            if local is None:
                return []
            valores = le_linha(self.cache, tabela, local[0], local[1])
            return [(local[0], local[1], valores)]

        # Nos outros casos, lê a tabela inteira e fica com as linhas que passam na condição
        linhas = le_linhas_com_posicao(self.cache, tabela)
        if onde is None:
            return linhas

        posicao = tabela.posicao_da_coluna(onde.coluna)
        return [
            linha for linha in linhas
            if _compara(linha[2][posicao], onde.operador, onde.valor)
        ]

    # ------------------------------------------------------------------
    # Um método para cada comando
    # ------------------------------------------------------------------

    def _executa_insert(self, comando):
        tabela = self.catalogo.busca(comando.tabela)

        # A primeira coluna tem índice e não pode se repetir: confere ANTES de gravar
        if tabela.arvore is not None:
            chave = chave_do_indice(comando.valores[0])
            if tabela.arvore.buscar(chave) is not None:
                raise ErroSQL(
                    f"já existe uma linha com {tabela.colunas[0].nome} = {comando.valores[0]} "
                    "(a primeira coluna da tabela não pode se repetir)"
                )

        pagina, slot = insere_linha(self.cache, tabela, comando.valores)
        if tabela.arvore is not None:
            tabela.arvore.inserir(chave, pagina, slot)

        self.cache.flush()                   # grava no disco já
        return ["OK 1"]

    def _executa_select(self, comando):
        tabela = self.catalogo.busca(comando.tabela)
        linhas = [valores for _, _, valores in self._acha_linhas(tabela, comando.onde)]

        saida = ["|".join(str(valor) for valor in linha) for linha in linhas]
        saida.append("(1 linha)" if len(linhas) == 1 else f"({len(linhas)} linhas)")
        return saida

    def _executa_delete(self, comando):
        tabela = self.catalogo.busca(comando.tabela)
        alvos = self._acha_linhas(tabela, comando.onde)      # acha TODAS antes de apagar qualquer uma

        for pagina, slot, valores in alvos:
            remove_linha(self.cache, tabela, pagina, slot)
            if tabela.arvore is not None:
                # É aqui que a árvore B+ redistribui e funde nós, se algum ficar pequeno demais
                tabela.arvore.remover(chave_do_indice(valores[0]))

        self.cache.flush()
        return [f"OK {len(alvos)}"]

    def _executa_update(self, comando):
        tabela = self.catalogo.busca(comando.tabela)
        alvos = self._acha_linhas(tabela, comando.onde)

        # O SET muda a primeira coluna (a do índice)? Então confere ANTES de mudar qualquer linha,
        # para um erro nunca deixar o UPDATE pela metade.
        novo_valor_da_chave = None
        for atribuicao in comando.atribuicoes:
            if tabela.arvore is not None and atribuicao.coluna == tabela.colunas[0].nome:
                novo_valor_da_chave = atribuicao.valor

        if novo_valor_da_chave is not None and len(alvos) > 1:
            raise ErroSQL(
                f"não dá para mudar a coluna '{tabela.colunas[0].nome}' de {len(alvos)} linhas de uma vez: "
                "ela não pode se repetir"
            )
        if novo_valor_da_chave is not None and len(alvos) == 1:
            if (novo_valor_da_chave != alvos[0][2][0]
                    and tabela.arvore.buscar(chave_do_indice(novo_valor_da_chave)) is not None):
                raise ErroSQL(
                    f"já existe uma linha com {tabela.colunas[0].nome} = {novo_valor_da_chave} "
                    "(a primeira coluna da tabela não pode se repetir)"
                )

        for pagina, slot, valores in alvos:
            novos = list(valores)
            for atribuicao in comando.atribuicoes:
                novos[tabela.posicao_da_coluna(atribuicao.coluna)] = atribuicao.valor

            atualiza_linha(self.cache, tabela, pagina, slot, novos)    # a linha fica no mesmo (página, slot)

            # Mudou o valor da coluna do índice: tira a chave antiga e coloca a nova, apontando para o mesmo lugar
            if tabela.arvore is not None and novos[0] != valores[0]:
                tabela.arvore.remover(chave_do_indice(valores[0]))
                tabela.arvore.inserir(chave_do_indice(novos[0]), pagina, slot)

        self.cache.flush()
        return [f"OK {len(alvos)}"]

    # ------------------------------------------------------------------
    # Fechar
    # ------------------------------------------------------------------

    def fecha(self):
        """Grava tudo no disco e fecha o arquivo."""
        self.cache.close()

    # Permite usar:  with MiniDB("dados.db") as banco: ...
    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, erro):
        self.fecha()


def _compara(valor_da_linha, operador, valor):
    """Aplica o operador do WHERE (=, <>, <, <=, >, >=)."""
    if operador == "=":
        return valor_da_linha == valor
    if operador == "<>":
        return valor_da_linha != valor
    if operador == "<":
        return valor_da_linha < valor
    if operador == "<=":
        return valor_da_linha <= valor
    if operador == ">":
        return valor_da_linha > valor
    return valor_da_linha >= valor           # ">="
