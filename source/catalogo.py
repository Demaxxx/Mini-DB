"""M4 - Catálogo: a "lista de tabelas" do banco.

O catálogo responde perguntas como: "a tabela aluno existe?", "quais são as
colunas dela?", "em que página estão os dados dela?".

Ele fica gravado DENTRO do arquivo do banco e é relido toda vez que o
arquivo é aberto. Por isso as tabelas continuam existindo quando outro
processo abre o mesmo arquivo.

Como o arquivo do banco é organizado (páginas de 4096 bytes):

    página 0      -> cabeçalho do arquivo (assinatura "MDB1", tamanho da página, versão)
    página 1      -> catálogo (este arquivo)
    página 2 em diante -> dados das tabelas

Layout da página 1 (catálogo):

    Cabeçalho (16 bytes): quantidade de tabelas (2 bytes) | reservado (14 bytes)
    Depois, uma "ficha" de tamanho fixo para cada tabela:
        nome (32 bytes) | quantidade de colunas (1) | primeira página de dados (4)
        e 8 espaços de coluna, cada um com: nome (32) | tipo (1) | tamanho (1)
"""

import struct

from .erros import ErroSQL
from .storage import PAGE_SIZE, HEADER_SIZE

TAMANHO_INT = 4            # um INT ocupa 4 bytes
MAX_NOME = 32              # tamanho máximo do nome de tabela ou coluna (em bytes)
MAX_COLUNAS = 8            # máximo de colunas por tabela
MAX_CHAR = 255             # maior tamanho permitido para CHAR(n)

CODIGO_TIPO = {"INT": 1, "CHAR": 2}
NOME_TIPO = {1: "INT", 2: "CHAR"}

FORMATO_CATALOGO = "<H"                                   # quantidade de tabelas
FORMATO_TABELA = "<32sBI" + "32sBB" * MAX_COLUNAS         # uma ficha de tabela
TAMANHO_FICHA = struct.calcsize(FORMATO_TABELA)           # 309 bytes
MAX_TABELAS = (PAGE_SIZE - HEADER_SIZE) // TAMANHO_FICHA  # 13 tabelas

PAGINA_CATALOGO = 1


class Coluna:
    """Uma coluna da tabela: nome, tipo (INT ou CHAR) e tamanho em bytes."""

    def __init__(self, nome, tipo, tamanho):
        self.nome = nome
        self.tipo = tipo
        self.tamanho = tamanho

    def __repr__(self):
        if self.tipo == "CHAR":
            return f"{self.nome} CHAR({self.tamanho})"
        return f"{self.nome} INT"


class Tabela:
    """Uma tabela: nome, colunas e a página onde começam os dados dela."""

    def __init__(self, nome, colunas, primeira_pagina):
        self.nome = nome
        self.colunas = colunas
        self.primeira_pagina = primeira_pagina

    @property
    def tamanho_registro(self):
        """Quantos bytes ocupa uma linha da tabela (soma das colunas)."""
        return sum(coluna.tamanho for coluna in self.colunas)

    @property
    def registros_por_pagina(self):
        return (PAGE_SIZE - HEADER_SIZE) // self.tamanho_registro

    def posicao_da_coluna(self, nome):
        """Número da coluna (0, 1, 2...) ou None se ela não existe."""
        for i, coluna in enumerate(self.colunas):
            if coluna.nome == nome:
                return i
        return None


class Catalogo:
    """Lê e grava a lista de tabelas na página 1 do arquivo."""

    def __init__(self, cache):
        self.cache = cache
        self.tabelas = {}           # nome da tabela -> Tabela
        self._le_da_pagina()

    # ------------------------------------------------------------------
    # Perguntas que o resto do programa faz
    # ------------------------------------------------------------------

    def existe(self, nome):
        return nome in self.tabelas

    def busca(self, nome):
        """Devolve a Tabela ou dá ErroSQL se ela não existe."""
        if nome not in self.tabelas:
            raise ErroSQL(f"a tabela '{nome}' não existe")
        return self.tabelas[nome]

    def cria_tabela(self, nome, colunas):
        """Cria a tabela: reserva a primeira página de dados e grava o catálogo."""
        primeira_pagina = self.cache.nova_pagina()      # página nova e vazia
        tabela = Tabela(nome, colunas, primeira_pagina)
        self.tabelas[nome] = tabela
        self._grava_na_pagina()
        return tabela

    # ------------------------------------------------------------------
    # Ler e gravar a página 1
    # ------------------------------------------------------------------

    def _le_da_pagina(self):
        pagina = self.cache.get_page(PAGINA_CATALOGO)
        (quantidade,) = struct.unpack_from(FORMATO_CATALOGO, pagina, 0)

        if quantidade > MAX_TABELAS:
            raise ValueError("Catálogo corrompido: quantidade de tabelas inválida")

        posicao = HEADER_SIZE
        for _ in range(quantidade):
            campos = struct.unpack_from(FORMATO_TABELA, pagina, posicao)
            nome = campos[0].rstrip(b"\0").decode("utf-8")
            n_colunas = campos[1]
            primeira_pagina = campos[2]

            colunas = []
            for i in range(n_colunas):
                nome_coluna, codigo, tamanho = campos[3 + i * 3: 6 + i * 3]
                colunas.append(Coluna(
                    nome_coluna.rstrip(b"\0").decode("utf-8"),
                    NOME_TIPO[codigo],
                    tamanho,
                ))

            self.tabelas[nome] = Tabela(nome, colunas, primeira_pagina)
            posicao += TAMANHO_FICHA

    def _grava_na_pagina(self):
        pagina = bytearray(PAGE_SIZE)
        struct.pack_into(FORMATO_CATALOGO, pagina, 0, len(self.tabelas))

        posicao = HEADER_SIZE
        for tabela in self.tabelas.values():
            campos = [tabela.nome.encode("utf-8"), len(tabela.colunas), tabela.primeira_pagina]
            for coluna in tabela.colunas:
                campos += [coluna.nome.encode("utf-8"), CODIGO_TIPO[coluna.tipo], coluna.tamanho]
            # Os espaços de coluna que sobram ficam zerados
            for _ in range(MAX_COLUNAS - len(tabela.colunas)):
                campos += [b"", 0, 0]

            struct.pack_into(FORMATO_TABELA, pagina, posicao, *campos)
            posicao += TAMANHO_FICHA

        self.cache.write_page(PAGINA_CATALOGO, pagina)
