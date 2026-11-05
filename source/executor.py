"""M4 - Executor: junta todos os passos e roda os comandos SQL.

O caminho de um comando:

    texto -> tokenizador -> parser -> análise semântica -> execução
              (peças)       (ordem)    (faz sentido?)      (um "if" por comando)

Arquivo do banco (páginas de 4096 bytes):
    página 0 -> cabeçalho do arquivo (assinatura "MDB1", tamanho da página, versão)
    página 1 -> catálogo (lista de tabelas)
    página 2 em diante -> dados das tabelas
"""

import struct

from .erros import ErroSQL
from .storage import PAGE_SIZE, DiskStorage
from .cache import BufferPool
from .tokenizador import tokeniza, divide_em_comandos, SIMBOLO
from .parser import parseia, CriaTabela, Insere, Seleciona
from .catalogo import Catalogo, PAGINA_CATALOGO
from .semantica import analisa
from .tabela import insere_linha, le_linhas

MAGICO_BANCO = b"MDB1"
FORMATO_CABECALHO_ARQUIVO = "<4sHH"     # assinatura, tamanho da página, versão
VERSAO = 1


class MiniDB:
    """Um banco de dados MiniDB guardado em um arquivo."""

    def __init__(self, caminho, capacidade_cache=8):
        self.disco = DiskStorage(caminho)
        self.cache = BufferPool(self.disco, capacidade=capacidade_cache)

        try:
            if self.disco.n_paginas == 0:
                self._cria_arquivo_novo()
            else:
                self._confere_arquivo_existente()
            self.catalogo = Catalogo(self.cache)      # relê a lista de tabelas da página 1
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
            tabela = self.catalogo.busca(comando.tabela)
            insere_linha(self.cache, tabela, comando.valores)
            self.cache.flush()
            return ["OK 1"]

        if isinstance(comando, Seleciona):
            return self._executa_select(comando)

        raise ErroSQL("comando desconhecido")

    def _executa_select(self, comando):
        tabela = self.catalogo.busca(comando.tabela)
        linhas = le_linhas(self.cache, tabela)

        # WHERE: fica só com as linhas que passam na condição
        if comando.onde is not None:
            posicao = tabela.posicao_da_coluna(comando.onde.coluna)
            linhas = [
                linha for linha in linhas
                if _compara(linha[posicao], comando.onde.operador, comando.onde.valor)
            ]

        saida = ["|".join(str(valor) for valor in linha) for linha in linhas]
        saida.append("(1 linha)" if len(linhas) == 1 else f"({len(linhas)} linhas)")
        return saida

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
