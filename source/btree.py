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

(A árvore também pode viver DENTRO de outro arquivo, como o arquivo do banco:
nesse caso a página meta é uma página qualquer, indicada por `pagina_meta`.)

Operações: buscar, inserir (com divisão de nó) e remover (com redistribuição
e fusão de nós). Quando dois nós se fundem, a página que sobra vai para uma
lista de páginas livres (guardada na página meta) e é reaproveitada depois.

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
FORMATO_META = "<4sIII"     # assinatura, página da raiz, máximo de chaves por nó, quantidade de páginas livres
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

# Quantas páginas livres cabem na página meta (4 bytes cada, depois dos 16 primeiros bytes)
MAX_LIVRES = (PAGE_SIZE - 16) // 4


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
    - `max_chaves` só vale para uma árvore NOVA. Numa que já existe,
      o valor gravado nela é usado. Valores pequenos (ex.: 4) servem para
      ver a árvore crescer, dividir e fundir nós com poucos dados.
    - Arquivo só do índice (como no M3): `BPlusTree(cache)`. Se o arquivo está
      vazio cria a árvore; se já tem páginas, lê a árvore da página 0.
    - Árvore dentro de um arquivo que tem outras coisas (como o arquivo do banco):
      `BPlusTree(cache, nova=True)` cria uma e `BPlusTree(cache, pagina_meta=N)`
      abre uma que já existe (N é o número da página meta dela).
    """

    def __init__(self, cache, max_chaves=MAX_CHAVES, pagina_meta=None, nova=False):
        self.cache = cache
        self.livres = []            # páginas que já foram de um nó e agora estão livres
        self._meta_mudou = False    # True quando a página meta precisa ser gravada
        self.redistribuicoes = 0    # quantas vezes um nó pegou chave emprestada (só para acompanhar)
        self.fusoes = 0             # quantas vezes dois nós viraram um só (só para acompanhar)

        if nova or (pagina_meta is None and cache.pager.n_paginas == 0):
            self._cria_arvore_nova(max_chaves)
        else:
            self.pagina_meta = 0 if pagina_meta is None else pagina_meta
            self._le_meta()

    @property
    def min_chaves(self):
        """Mínimo de chaves que um nó (que não seja a raiz) precisa ter."""
        return self.max_chaves // 2

    # ------------------------------------------------------------------
    # Página meta (página 0)
    # ------------------------------------------------------------------

    def _cria_arvore_nova(self, max_chaves):
        if not isinstance(max_chaves, int) or max_chaves < 3 or max_chaves > MAX_CHAVES:
            raise ValueError(f"max_chaves precisa estar entre 3 e {MAX_CHAVES}")

        self.max_chaves = max_chaves

        self.pagina_meta = self.cache.nova_pagina()      # num arquivo novo, vira a página 0
        pagina_raiz = self.cache.nova_pagina()           # e a raiz vira a página 1
        self.raiz = pagina_raiz

        self._grava_no(pagina_raiz, No(eh_folha=True))   # no começo a raiz é uma folha vazia
        self._grava_meta()

    def _grava_meta(self):
        pagina = bytearray(PAGE_SIZE)
        livres = self.livres[:MAX_LIVRES]       # se passar do limite, o resto simplesmente não é reaproveitado
        struct.pack_into(FORMATO_META, pagina, 0, MAGICO, self.raiz, self.max_chaves, len(livres))
        for i, numero in enumerate(livres):
            struct.pack_into("<I", pagina, 16 + i * 4, numero)
        self.cache.write_page(self.pagina_meta, pagina)
        self._meta_mudou = False

    def _le_meta(self):
        pagina = self.cache.get_page(self.pagina_meta)
        magico, raiz, max_chaves, n_livres = struct.unpack_from(FORMATO_META, pagina, 0)

        if magico != MAGICO:
            raise ValueError("Este arquivo não é um índice B+ válido")
        if n_livres > MAX_LIVRES:
            raise ValueError("Índice corrompido: lista de páginas livres inválida")

        self.raiz = raiz
        self.max_chaves = max_chaves
        self.livres = [struct.unpack_from("<I", pagina, 16 + i * 4)[0] for i in range(n_livres)]

    def _nova_pagina(self):
        """Devolve uma página para um nó novo: reaproveita uma livre ou cria no fim do arquivo."""
        if self.livres:
            self._meta_mudou = True
            return self.livres.pop()
        return self.cache.nova_pagina()

    def _libera_pagina(self, numero_pagina):
        """O nó dessa página não é mais usado: zera a página e guarda o número para reaproveitar."""
        self.cache.write_page(numero_pagina, bytes(PAGE_SIZE))
        self.livres.append(numero_pagina)
        self._meta_mudou = True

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

            numero_nova_raiz = self._nova_pagina()
            self._grava_no(numero_nova_raiz, nova_raiz)

            self.raiz = numero_nova_raiz
            self._meta_mudou = True

        if self._meta_mudou:                # a raiz mudou ou uma página livre foi usada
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
        pagina_nova = self._nova_pagina()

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
    # Remoção (com redistribuição e fusão de nós)
    # ------------------------------------------------------------------

    def remover(self, chave):
        """Tira a chave da árvore. Devolve (página, slot) que ela tinha, ou None se não existia.

        Remover pode deixar um nó com chaves de menos (abaixo de `min_chaves`).
        Quando isso acontece, o nó é consertado de um destes jeitos:
        - REDISTRIBUIÇÃO: pega emprestada uma chave de um nó vizinho que tem de sobra;
        - FUSÃO: se o vizinho também está no mínimo, os dois viram um nó só.
        A fusão tira uma chave do nó de cima, que pode ficar com chaves de menos
        também, e assim o conserto pode subir até a raiz.
        """
        self._confere_numero(chave, "Chave", CHAVE_MAXIMA)

        valor = self._remove_no(self.raiz, chave)
        if valor is None:
            return None

        # Se a raiz é um nó interno que ficou sem chaves, ela tem um filho só:
        # esse filho vira a nova raiz e a árvore perde um nível.
        raiz = self._le_no(self.raiz)
        if not raiz.eh_folha and len(raiz.chaves) == 0:
            raiz_antiga = self.raiz
            self.raiz = raiz.filhos[0]
            self._libera_pagina(raiz_antiga)

        if self._meta_mudou:
            self._grava_meta()
        return valor

    def _remove_no(self, numero_pagina, chave):
        """Remove a chave dentro do nó indicado (descendo pela árvore, se preciso)."""
        no = self._le_no(numero_pagina)

        if no.eh_folha:
            for i in range(len(no.chaves)):
                if no.chaves[i] == chave:
                    valor = no.valores[i]
                    del no.chaves[i]
                    del no.valores[i]
                    self._grava_no(numero_pagina, no)
                    return valor
            return None                      # a chave não está aqui

        # Nó interno: desce pelo filho certo e depois confere se ele ficou pequeno demais
        i = self._posicao_do_filho(no, chave)
        valor = self._remove_no(no.filhos[i], chave)
        if valor is None:
            return None

        filho = self._le_no(no.filhos[i])
        if len(filho.chaves) < self.min_chaves:
            self._conserta_filho(numero_pagina, no, i)
        return valor

    def _conserta_filho(self, numero_pai, pai, i):
        """O filho de número i do `pai` ficou com chaves de menos: redistribui ou funde."""
        numero_filho = pai.filhos[i]
        filho = self._le_no(numero_filho)

        # Os vizinhos (irmãos) do filho: o da esquerda e o da direita, se existirem
        tem_esquerda = i > 0
        tem_direita = i < len(pai.filhos) - 1
        esquerda = self._le_no(pai.filhos[i - 1]) if tem_esquerda else None
        direita = self._le_no(pai.filhos[i + 1]) if tem_direita else None

        # 1) REDISTRIBUIÇÃO: algum vizinho tem chave de sobra? Pega uma emprestada.
        if tem_esquerda and len(esquerda.chaves) > self.min_chaves:
            self._pega_da_esquerda(pai, i, esquerda, filho)
            self._grava_no(pai.filhos[i - 1], esquerda)
            self._grava_no(numero_filho, filho)
            self._grava_no(numero_pai, pai)
            return

        if tem_direita and len(direita.chaves) > self.min_chaves:
            self._pega_da_direita(pai, i, filho, direita)
            self._grava_no(numero_filho, filho)
            self._grava_no(pai.filhos[i + 1], direita)
            self._grava_no(numero_pai, pai)
            return

        # 2) FUSÃO: nenhum vizinho tem sobra. Junta o filho com um vizinho.
        if tem_esquerda:
            self._funde(pai, i - 1, esquerda, filho)        # o filho entra no vizinho da esquerda
            self._grava_no(pai.filhos[i - 1], esquerda)
            numero_que_sobra = numero_filho
            del pai.chaves[i - 1]
            del pai.filhos[i]
        else:
            self._funde(pai, i, filho, direita)             # o vizinho da direita entra no filho
            self._grava_no(numero_filho, filho)
            numero_que_sobra = pai.filhos[i + 1]
            del pai.chaves[i]
            del pai.filhos[i + 1]

        self._grava_no(numero_pai, pai)
        self._libera_pagina(numero_que_sobra)               # a página do nó que foi absorvido fica livre

    def _pega_da_esquerda(self, pai, i, esquerda, filho):
        """Redistribuição: o filho pega a última chave do vizinho da esquerda."""
        self.redistribuicoes += 1
        if filho.eh_folha:
            filho.chaves.insert(0, esquerda.chaves.pop())
            filho.valores.insert(0, esquerda.valores.pop())
            pai.chaves[i - 1] = filho.chaves[0]             # a chave guia do pai acompanha
        else:
            # Nó interno: a chave gira por cima, passando pelo pai
            filho.chaves.insert(0, pai.chaves[i - 1])
            filho.filhos.insert(0, esquerda.filhos.pop())
            pai.chaves[i - 1] = esquerda.chaves.pop()

    def _pega_da_direita(self, pai, i, filho, direita):
        """Redistribuição: o filho pega a primeira chave do vizinho da direita."""
        self.redistribuicoes += 1
        if filho.eh_folha:
            filho.chaves.append(direita.chaves.pop(0))
            filho.valores.append(direita.valores.pop(0))
            pai.chaves[i] = direita.chaves[0]
        else:
            filho.chaves.append(pai.chaves[i])
            filho.filhos.append(direita.filhos.pop(0))
            pai.chaves[i] = direita.chaves.pop(0)

    def _funde(self, pai, i, esquerdo, direito):
        """Fusão: coloca tudo que está no nó `direito` dentro do nó `esquerdo`.

        `i` é a posição, no pai, da chave guia que separa os dois nós.
        """
        self.fusoes += 1
        if esquerdo.eh_folha:
            esquerdo.chaves += direito.chaves
            esquerdo.valores += direito.valores
            esquerdo.proximo = direito.proximo              # a fila de folhas pula o nó que sumiu
        else:
            # Nó interno: a chave guia do pai desce para o meio dos dois
            esquerdo.chaves += [pai.chaves[i]] + direito.chaves
            esquerdo.filhos += direito.filhos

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