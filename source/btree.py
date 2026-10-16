"""M3 - Árvore B+ (índice).

Para que serve: achar um registro pelo id SEM ler a tabela inteira.
Você dá o id (a "chave") e a árvore devolve ONDE o registro está:
(número da página, número do slot).

Como a árvore é guardada: cada NÓ da árvore é uma PÁGINA de 4096 bytes
do arquivo de índice. A árvore usa o cache (M2) para ler e gravar essas
páginas; para o cache, um nó é uma página como outra qualquer.

Páginas do arquivo de índice:
    página 0  -> página "meta": diz onde está a raiz da árvore
    página 1+ -> nós da árvore (folhas e nós internos)

Dois tipos de nó:
    FOLHA   -> guarda as chaves e a posição de cada registro (página, slot)
    INTERNO -> guarda chaves "guia" e os números das páginas dos filhos
               (serve só para decidir por qual filho descer)

Layout de um nó dentro da página (veja também notes/M3.md):

    Cabeçalho (16 bytes):  tipo (1) | vazio (1) | n_chaves (2) | próxima folha (4) | reservado (8)

    Folha:    depois do cabeçalho, n entradas de 12 bytes:  chave | página | slot
    Interno:  depois do cabeçalho, o filho 0 (4 bytes) e depois
              n entradas de 8 bytes:  chave | filho
"""

import struct

from .storage import PAGE_SIZE, HEADER_SIZE, SLOTS_POR_PAGINA

MAGICO = b"BPT1"            # assinatura da página meta (para saber que é um índice)
FORMATO_META = "<4sII"      # assinatura, página da raiz, máximo de chaves por nó
FORMATO_CABECALHO = "<BxHI"  # tipo, (1 byte vazio), quantidade de chaves, próxima folha
FORMATO_ENTRADA_FOLHA = "<III"      # chave, página do registro, slot do registro
FORMATO_ENTRADA_INTERNO = "<II"     # chave, página do filho à direita

TIPO_FOLHA = 1
TIPO_INTERNO = 2

TAMANHO_ENTRADA_FOLHA = 12   # 3 números de 4 bytes
TAMANHO_ENTRADA_INTERNO = 8  # 2 números de 4 bytes

# Quantas chaves cabem em uma folha: (4096 - 16) // 12 = 340.
# Usamos esse mesmo limite para os nós internos (neles caberiam mais).
MAX_CHAVES = (PAGE_SIZE - HEADER_SIZE) // TAMANHO_ENTRADA_FOLHA

CHAVE_MAXIMA = 2 ** 32 - 1   # a chave é guardada em 4 bytes


class No:
    """Um nó da árvore, já "aberto" na memória (listas normais do Python)."""

    def __init__(self, eh_folha):
        self.eh_folha = eh_folha
        self.chaves = []      # chaves, sempre em ordem crescente
        self.valores = []     # só folha: (página, slot) de cada chave
        self.filhos = []      # só interno: números das páginas dos filhos
        self.proximo = 0      # só folha: página da próxima folha (0 = não tem)


class BPlusTree:
    """Árvore B+ que guarda chave -> (página, slot) em um arquivo.

    - `cache` é um BufferPool (M2) ligado ao arquivo do índice.
    - `max_chaves` só vale para um arquivo NOVO. Num arquivo que já existe,
      o valor gravado nele é usado. Valores pequenos (ex.: 4) servem para
      ver a árvore crescer e dividir nós com poucos dados.
    """

    def __init__(self, cache, max_chaves=MAX_CHAVES):
        self.cache = cache

        if cache.pager.n_paginas == 0:
            self._cria_arvore_nova(max_chaves)
        else:
            self._le_meta()

    # ------------------------------------------------------------------
    # Página meta (página 0)
    # ------------------------------------------------------------------

    def _cria_arvore_nova(self, max_chaves):
        if not isinstance(max_chaves, int) or max_chaves < 3 or max_chaves > MAX_CHAVES:
            raise ValueError(f"max_chaves precisa estar entre 3 e {MAX_CHAVES}")

        self.max_chaves = max_chaves

        pagina_meta = self.cache.nova_pagina()      # vira a página 0
        pagina_raiz = self.cache.nova_pagina()      # vira a página 1
        self.raiz = pagina_raiz

        self._grava_no(pagina_raiz, No(eh_folha=True))   # no começo a raiz é uma folha vazia
        self._grava_meta()

    def _grava_meta(self):
        pagina = bytearray(PAGE_SIZE)
        struct.pack_into(FORMATO_META, pagina, 0, MAGICO, self.raiz, self.max_chaves)
        self.cache.write_page(0, pagina)

    def _le_meta(self):
        pagina = self.cache.get_page(0)
        magico, raiz, max_chaves = struct.unpack_from(FORMATO_META, pagina, 0)

        if magico != MAGICO:
            raise ValueError("Este arquivo não é um índice B+ válido")

        self.raiz = raiz
        self.max_chaves = max_chaves

    # ------------------------------------------------------------------
    # Ler e gravar um nó (converter página <-> objeto No)
    # ------------------------------------------------------------------

    def _le_no(self, numero_pagina):
        """Lê uma página pelo cache e transforma em um objeto No."""
        pagina = self.cache.get_page(numero_pagina)
        tipo, n_chaves, proximo = struct.unpack_from(FORMATO_CABECALHO, pagina, 0)

        if tipo not in (TIPO_FOLHA, TIPO_INTERNO):
            raise ValueError(f"A página {numero_pagina} não é um nó da árvore")

        no = No(eh_folha=(tipo == TIPO_FOLHA))
        posicao = HEADER_SIZE

        if no.eh_folha:
            no.proximo = proximo
            for _ in range(n_chaves):
                chave, pag, slot = struct.unpack_from(FORMATO_ENTRADA_FOLHA, pagina, posicao)
                no.chaves.append(chave)
                no.valores.append((pag, slot))
                posicao += TAMANHO_ENTRADA_FOLHA
        else:
            (filho0,) = struct.unpack_from("<I", pagina, posicao)
            no.filhos.append(filho0)
            posicao += 4
            for _ in range(n_chaves):
                chave, filho = struct.unpack_from(FORMATO_ENTRADA_INTERNO, pagina, posicao)
                no.chaves.append(chave)
                no.filhos.append(filho)
                posicao += TAMANHO_ENTRADA_INTERNO

        return no

    def _grava_no(self, numero_pagina, no):
        """Transforma o No em 4096 bytes e entrega para o cache gravar."""
        pagina = bytearray(PAGE_SIZE)
        tipo = TIPO_FOLHA if no.eh_folha else TIPO_INTERNO
        struct.pack_into(FORMATO_CABECALHO, pagina, 0, tipo, len(no.chaves), no.proximo)
        posicao = HEADER_SIZE

        if no.eh_folha:
            for chave, (pag, slot) in zip(no.chaves, no.valores):
                struct.pack_into(FORMATO_ENTRADA_FOLHA, pagina, posicao, chave, pag, slot)
                posicao += TAMANHO_ENTRADA_FOLHA
        else:
            struct.pack_into("<I", pagina, posicao, no.filhos[0])
            posicao += 4
            # as chaves andam junto com os filhos da direita (do filho 1 em diante)
            for chave, filho in zip(no.chaves, no.filhos[1:]):
                struct.pack_into(FORMATO_ENTRADA_INTERNO, pagina, posicao, chave, filho)
                posicao += TAMANHO_ENTRADA_INTERNO

        self.cache.write_page(numero_pagina, pagina)

    # ------------------------------------------------------------------
    # Funções auxiliares
    # ------------------------------------------------------------------

    def _confere_numero(self, valor, nome, maximo):
        if not isinstance(valor, int) or valor < 0 or valor > maximo:
            raise ValueError(f"{nome} inválido: {valor} (use um inteiro de 0 até {maximo})")

    def _posicao_do_filho(self, no, chave):
        """Num nó interno, diz por qual filho descer para achar a chave.

        Regra: o filho i guarda as chaves MENORES que chaves[i];
        o filho seguinte guarda as chaves IGUAIS OU MAIORES.
        Então descemos pelo filho de número = quantas chaves do nó são <= chave.
        """
        i = 0
        while i < len(no.chaves) and chave >= no.chaves[i]:
            i += 1
        return i

    # ------------------------------------------------------------------
    # Busca
    # ------------------------------------------------------------------

    def buscar(self, chave):
        """Devolve (página, slot) do registro, ou None se a chave não existe."""
        self._confere_numero(chave, "Chave", CHAVE_MAXIMA)

        # Desce da raiz até uma folha, lendo um nó por nível
        pagina = self.raiz
        no = self._le_no(pagina)
        while not no.eh_folha:
            pagina = no.filhos[self._posicao_do_filho(no, chave)]
            no = self._le_no(pagina)

        # Chegou na folha: procura a chave dentro dela
        for i in range(len(no.chaves)):
            if no.chaves[i] == chave:
                return no.valores[i]
        return None

    # ------------------------------------------------------------------
    # Inserção
    # ------------------------------------------------------------------

    def inserir(self, chave, pagina, slot):
        """Guarda: a chave está no registro (pagina, slot).

        Chave repetida dá ValueError (o id de um aluno é único).
        """
        self._confere_numero(chave, "Chave", CHAVE_MAXIMA)
        self._confere_numero(pagina, "Página", CHAVE_MAXIMA)
        self._confere_numero(slot, "Slot", SLOTS_POR_PAGINA - 1)

        resultado = self._insere_no(self.raiz, chave, (pagina, slot))

        # Se a raiz dividiu, a árvore ganha um nível novo:
        # criamos uma nova raiz com os dois pedaços como filhos.
        if resultado is not None:
            chave_que_sobe, pagina_nova = resultado

            nova_raiz = No(eh_folha=False)
            nova_raiz.chaves = [chave_que_sobe]
            nova_raiz.filhos = [self.raiz, pagina_nova]

            numero_nova_raiz = self.cache.nova_pagina()
            self._grava_no(numero_nova_raiz, nova_raiz)

            self.raiz = numero_nova_raiz
            self._grava_meta()

    def _insere_no(self, numero_pagina, chave, valor):
        """Insere dentro do nó indicado (descendo pela árvore, se preciso).

        Devolve None se tudo coube.
        Se o nó DIVIDIU, devolve (chave_que_sobe, página_do_novo_nó),
        para o nó de cima encaixar o novo pedaço.
        """
        no = self._le_no(numero_pagina)

        if no.eh_folha:
            # Acha a posição certa (as chaves ficam em ordem)
            i = 0
            while i < len(no.chaves) and no.chaves[i] < chave:
                i += 1

            if i < len(no.chaves) and no.chaves[i] == chave:
                raise ValueError(f"A chave {chave} já existe no índice")

            no.chaves.insert(i, chave)
            no.valores.insert(i, valor)
        else:
            # Desce pelo filho certo e vê se ele dividiu
            i = self._posicao_do_filho(no, chave)
            resultado = self._insere_no(no.filhos[i], chave, valor)

            if resultado is None:
                return None          # o filho resolveu sozinho; este nó não mudou

            chave_que_sobe, pagina_nova = resultado
            no.chaves.insert(i, chave_que_sobe)
            no.filhos.insert(i + 1, pagina_nova)

        # Coube? Então é só gravar. Passou do limite? Divide.
        if len(no.chaves) <= self.max_chaves:
            self._grava_no(numero_pagina, no)
            return None

        return self._divide(numero_pagina, no)

    def _divide(self, numero_pagina, no):
        """Divide um nó cheio demais em dois. Devolve (chave_que_sobe, página_nova)."""
        meio = len(no.chaves) // 2
        direita = No(eh_folha=no.eh_folha)
        pagina_nova = self.cache.nova_pagina()

        if no.eh_folha:
            # A metade da direita vai para o nó novo.
            direita.chaves = no.chaves[meio:]
            direita.valores = no.valores[meio:]
            no.chaves = no.chaves[:meio]
            no.valores = no.valores[:meio]

            # Mantém a "fila" de folhas: esquerda -> direita -> (a que vinha depois)
            direita.proximo = no.proximo
            no.proximo = pagina_nova

            # Na folha, a chave COPIA para cima (ela continua na folha da direita)
            chave_que_sobe = direita.chaves[0]
        else:
            # No nó interno, a chave do meio SOBE de vez (não fica em nenhum dos dois)
            chave_que_sobe = no.chaves[meio]
            direita.chaves = no.chaves[meio + 1:]
            direita.filhos = no.filhos[meio + 1:]
            no.chaves = no.chaves[:meio]
            no.filhos = no.filhos[:meio + 1]

        self._grava_no(numero_pagina, no)
        self._grava_no(pagina_nova, direita)
        return chave_que_sobe, pagina_nova

    # ------------------------------------------------------------------
    # Informações úteis
    # ------------------------------------------------------------------

    def altura(self):
        """Quantos nós a busca visita (da raiz até a folha). Árvore só com a raiz = 1."""
        niveis = 1
        no = self._le_no(self.raiz)
        while not no.eh_folha:
            no = self._le_no(no.filhos[0])
            niveis += 1
        return niveis

    def listar(self):
        """Devolve todas as entradas [(chave, (página, slot)), ...] em ordem de chave.

        Vai até a primeira folha e depois segue a "fila" de folhas.
        """
        no = self._le_no(self.raiz)
        while not no.eh_folha:
            no = self._le_no(no.filhos[0])

        entradas = []
        while True:
            entradas.extend(zip(no.chaves, no.valores))
            if no.proximo == 0:
                break
            no = self._le_no(no.proximo)
        return entradas

    def fecha(self):
        """Grava tudo no disco e fecha o arquivo do índice."""
        self.cache.close()

    # Permite usar:  with BPlusTree(cache) as arvore: ...
    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, erro):
        self.fecha()