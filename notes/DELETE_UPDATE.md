# Extra — DELETE, UPDATE e remoção na árvore B+ (redistribuição e fusão)

## Para que serve

Até o M4 o banco só sabia **guardar** e **ler**. Agora ele também sabe **apagar** e **mudar** linhas:

```sql
UPDATE aluno SET nome = 'Ana Maria' WHERE id = 1;
UPDATE aluno SET matricula = 20269999, nome = 'Bruno Silva' WHERE id = 2;
DELETE FROM aluno WHERE id = 3;
DELETE FROM aluno;                 -- sem WHERE apaga TODAS as linhas
```

A resposta é `OK n`, onde `n` é a quantidade de linhas afetadas (`OK 0` se nenhuma passou no `WHERE`).

O ponto principal do trabalho está dentro do `DELETE`: quando uma chave sai da **árvore B+** (o índice), um nó pode ficar com chaves de menos. Aí a árvore se conserta sozinha, de dois jeitos: **redistribuição** (pega emprestado do vizinho) ou **fusão** (junta dois nós em um).

## Primeiro: as tabelas passaram a ter índice

Para a árvore B+ servir de alguma coisa, ela precisa estar ligada às tabelas. Foi o que foi feito:

- Se a **primeira coluna** da tabela é `INT`, o banco cria uma árvore B+ para ela. Ela guarda `valor da coluna -> (página, slot) da linha`.
- Por isso o valor da primeira coluna **não pode se repetir**. Um `INSERT` com valor repetido dá erro e não grava nada.
- Se a primeira coluna não é `INT` (por exemplo `CHAR`), a tabela fica **sem índice** e aceita repetidos.
- O índice mora **dentro do arquivo do banco** (as páginas dele ficam no meio das páginas de dados). A "ficha" da tabela, no catálogo, guarda em que página fica a página meta do índice.
- `WHERE primeira_coluna = valor` usa o índice: desce pela árvore e vai direto na linha, sem ler a tabela toda. Os outros `WHERE` (`>`, `<`, outra coluna...) continuam lendo tudo.
- O índice é mantido em dia por `INSERT`, `UPDATE` e `DELETE`.
- Números negativos: a árvore guarda chaves sem sinal, então a chave do índice é `id + 2^31`. Somar o mesmo número em todos mantém a ordem (-5 continua menor que 0).

## Como o DELETE funciona

1. **Acha as linhas** que passam no `WHERE` (pelo índice, se for `WHERE chave = valor`; senão lendo a tabela).
2. Para cada linha achada:
   - **apaga o slot** na página de dados;
   - **tira a chave do índice** (`BPlusTree.remover`), e é aqui que a árvore redistribui ou funde nós.
3. Grava tudo no disco.

### Como uma linha é apagada na página de dados

Cada linha ocupa um **slot** de tamanho fixo. Agora o slot começa com **1 byte de "ativa"**: `1` = tem uma linha, `0` = slot apagado.

```text
Cabeçalho da página (16 bytes): slots usados (2) | slots apagados (2) | próxima página (4) | reservado (8)
Slots:  | ativa (1) | colunas ... | ativa (1) | colunas ... | ...
```

Apagar uma linha é só **zerar o slot** (o byte "ativa" vira 0) e contar +1 em "slots apagados". Quando entra uma linha nova, o banco procura primeiro um slot apagado para **reaproveitar**; só se não houver nenhum é que ele usa o fim da última página. Por isso apagar e inserir de novo **não faz o arquivo crescer**.

Consequência: o `SELECT *` mostra as linhas na ordem em que elas estão nas páginas, e um slot reaproveitado pode aparecer fora da ordem de inserção.

Com o byte novo, uma linha de `aluno (id INT, matricula INT, nome CHAR(20))` passa a ter 1 + 4 + 4 + 20 = **29 bytes** (cabem 140 por página).

## A remoção na árvore B+

### Quando um nó fica "pequeno demais"

Todo nó que **não é a raiz** precisa ter pelo menos `max_chaves ÷ 2` chaves (arredondado para baixo). É o mínimo (`min_chaves`). Com nós de no máximo 4 chaves, o mínimo é 2.

Tirar uma chave pode deixar um nó abaixo do mínimo. Isso se chama **underflow**. O conserto é sempre feito pelo **nó pai**, olhando os **vizinhos** (irmãos) do nó pequeno:

```text
1. O vizinho da ESQUERDA tem chave de sobra (mais que o mínimo)?  -> REDISTRIBUIÇÃO com ele
2. Senão, o vizinho da DIREITA tem chave de sobra?                -> REDISTRIBUIÇÃO com ele
3. Senão (os vizinhos estão no mínimo)                            -> FUSÃO com um vizinho
```

### Caso simples: sem underflow

Se o nó continua com chaves suficientes, só a chave é tirada. Nada mais muda.

```text
Antes:   [30]            Remove 50:   [30]
        /    \                       /    \
  [10,20]  [30,40,50]          [10,20]  [30,40]      (o nó ainda tem 2 chaves: ok)
```

### Redistribuição (empréstimo) entre folhas

O nó pequeno pega **uma chave** do vizinho que tem de sobra. A **chave guia** do pai é atualizada para continuar separando os dois nós.

```text
Antes:   [30]               Remove 10:   [40]
        /    \                          /    \
  [10,20]  [30,40,50]             [20,30]  [40,50]
```

- Remover o 10 deixou a folha da esquerda com só 1 chave (o mínimo é 2).
- A folha da direita tinha 3 e emprestou a primeira chave (30).
- A chave guia do pai passou de 30 para 40 (a primeira chave da folha da direita).

Se o empréstimo vem do vizinho da **esquerda**, é a **última** chave dele que passa para o início do nó pequeno, e a chave guia vira a primeira chave do nó pequeno.

### Redistribuição entre nós internos

Num nó interno a chave não vai direto de um nó para o outro: ela **gira pelo pai**. A chave guia do pai **desce** para o nó pequeno, e a chave do vizinho **sobe** para ocupar o lugar dela no pai. Junto com a chave vai também um **filho** (um ponteiro), para o nó pequeno continuar com N + 1 filhos para N chaves.

Exemplo real dos testes (nós de até 3 chaves, mínimo 1):

```text
Antes (id 10, 20, ..., 120, depois de remover 10, 20, 30 e 40):

              [70]
         /            \
      [60]          [90, 110]
      /   \         /   |    \
   [50]  [60]   [70,80] [90,100] [110,120]

Remove 50:  a folha [50] fica vazia e funde com [60]  ->  o nó interno [60] fica SEM chaves.
O vizinho da direita [90, 110] tem 2 chaves (sobra!), então empresta:

              [90]
         /            \
      [70]           [110]
      /   \          /    \
   [60]  [70,80]  [90,100] [110,120]
```

A chave 70 desceu da raiz para o nó da esquerda, a chave 90 subiu para a raiz, e o filho `[70,80]` mudou de dono.

### Fusão (merge)

Quando nenhum vizinho tem de sobra, não dá para emprestar. Então o nó pequeno e um vizinho **viram um nó só**:

```text
Antes:   [30]                Remove 50 e depois 40:
        /    \
  [10,20]  [30,40,50]        [10,20] + [30]  ->  [10,20,30]   (e a chave guia 30 do pai some)
```

- **Folhas:** as chaves do nó da direita são copiadas para o da esquerda, a "fila de folhas" pula o nó que sumiu e a chave guia é tirada do pai.
- **Nós internos:** a chave guia do pai **desce** para o meio, entre as chaves dos dois nós, e depois vêm os filhos de ambos.

Cabe sempre num nó só? Sim: o nó pequeno tem `mínimo − 1` chaves e o vizinho tem exatamente o mínimo, então o total é no máximo `max_chaves`.

### O conserto pode subir até a raiz

A fusão **tira uma chave do pai**, e o pai também pode ficar pequeno demais. Aí ele é consertado do mesmo jeito (redistribui ou funde com os vizinhos dele), e assim por diante, subindo nível por nível.

Se a **raiz** é um nó interno e fica **sem nenhuma chave** (só com um filho), esse filho vira a nova raiz e a árvore **perde um nível**. Esvaziar a tabela inteira deixa a árvore só com a raiz (altura 1).

### Páginas livres

Quando dois nós se fundem, a página do nó que foi absorvido não é mais usada. Ela é **zerada** e o número dela vai para uma **lista de páginas livres**, guardada na página meta do índice (cabem até 1020). Quando a árvore precisa de um nó novo (divisão), ela usa uma página dessa lista antes de aumentar o arquivo.

## Um exemplo passo a passo (rodando `python demo.py`)

Tabela com 12 linhas (id 10, 20, ..., 120) e nós de até 4 chaves (mínimo 2):

```text
Inicio:                   [30, 50, 70, 90]
                [10, 20]   [30, 40]   [50, 60]   [70, 80]   [90, 100, 110, 120]
```

**`DELETE FROM aluno WHERE id = 80;`** → o nó `[70, 80]` ficou com 1 chave. O vizinho da direita tinha 4 e emprestou o 90 (**1 redistribuição**):

```text
                          [30, 50, 70, 100]
                [10, 20]   [30, 40]   [50, 60]   [70, 90]   [100, 110, 120]
```

**`DELETE FROM aluno WHERE id = 70;`** → de novo: o nó ficou pequeno e o vizinho da direita emprestou o 100 (**1 redistribuição**):

```text
                          [30, 50, 70, 110]
                [10, 20]   [30, 40]   [50, 60]   [90, 100]   [110, 120]
```

**`DELETE FROM aluno WHERE id <= 60;`** → apaga 6 linhas. Os vizinhos ficam no mínimo e não dá para emprestar, então os nós se **fundem** (3 fusões). Sobram:

```text
                                [110]
                      [90, 100]       [110, 120]
```

**`DELETE FROM aluno WHERE id >= 110;`** → outra fusão. A raiz fica sem chaves e a árvore perde um nível (altura 1):

```text
                                [90, 100]
```

## UPDATE

O `UPDATE` tem dois casos:

**1. Muda colunas que não são o índice** (por exemplo `nome`): o banco acha a linha e **sobrescreve** o slot. A linha continua no mesmo `(página, slot)`, então o índice **não muda**.

**2. Muda a primeira coluna** (a do índice): a linha continua no mesmo slot, mas a árvore precisa ser atualizada: o banco **tira a chave antiga** (`remover`, que pode redistribuir ou fundir nós) e **coloca a nova** (`inserir`, que pode dividir nós), apontando para o mesmo lugar.

Regras para mudar a chave (para o valor nunca se repetir):

- Se o novo valor **já existe** em outra linha → `ERRO: já existe uma linha com id = ...`.
- Se o `UPDATE` pegaria **mais de uma linha** → `ERRO: não dá para mudar a coluna 'id' de N linhas de uma vez`. (Todas ficariam com o mesmo valor.)
- Trocar o valor pelo mesmo valor que ele já tem é permitido.

**Tudo é conferido antes de mexer em qualquer linha.** Se der erro, nada foi alterado: um `UPDATE` nunca fica pela metade.

O novo valor segue as mesmas regras do `INSERT`: tipo certo (número em `INT`, texto em `CHAR`), `INT` dentro do limite e texto que cabe no `CHAR(n)`.

## Mudanças no arquivo do banco

Para guardar o índice e os slots apagados, o formato do arquivo mudou. A versão no cabeçalho (página 0) passou de 1 para **2**:

| O que mudou | Antes (M4) | Agora |
|-------------|------------|-------|
| Linha na página | só as colunas | 1 byte "ativa" + as colunas |
| Cabeçalho da página de dados | linhas (2) \| vazio (2) \| próxima (4) | slots usados (2) \| slots apagados (2) \| próxima (4) |
| Ficha da tabela (catálogo) | 309 bytes | 313 bytes: ganhou a página meta do índice (4 bytes) |
| Página meta do índice | assinatura, raiz, máximo de chaves | + quantidade de páginas livres e a lista delas |

Um arquivo `.db` criado antes dessa mudança (versão 1) é recusado com a mensagem `Este banco foi criado por outra versão do MiniDB ... Crie um banco novo.` É só apagar o arquivo e criar outro.

## O que cada função faz

**`source/btree.py`**

| Função / método | O que faz |
|-----------------|-----------|
| `remover(chave)` | Tira a chave da árvore. Devolve `(página, slot)` dela ou `None` se não existia |
| `_remove_no` | Desce até a folha, tira a chave e, na volta, confere se o filho ficou pequeno demais |
| `_conserta_filho` | Decide entre redistribuir (esquerda, depois direita) ou fundir |
| `_pega_da_esquerda` / `_pega_da_direita` | Redistribuição (folha e nó interno) |
| `_funde` | Fusão (folha e nó interno) |
| `_libera_pagina` / `_nova_pagina` | Lista de páginas livres |
| `min_chaves` | Mínimo de chaves de um nó que não é a raiz |
| `redistribuicoes`, `fusoes` | Contadores, só para acompanhar o que a árvore fez |

A árvore também ganhou o jeito de viver dentro de outro arquivo: `BPlusTree(cache, nova=True)` cria uma e `BPlusTree(cache, pagina_meta=N)` abre uma que já existe. O jeito antigo (`BPlusTree(cache)` num arquivo só do índice) continua igual.

**`source/tabela.py`**

| Função | O que faz |
|--------|-----------|
| `insere_linha` | Reaproveita um slot apagado ou usa o fim da última página. Devolve `(página, slot)` |
| `le_linha` | Lê a linha de um `(página, slot)` (ou `None` se está apagada) |
| `le_linhas_com_posicao` | Todas as linhas ativas, com a posição de cada uma |
| `atualiza_linha` | Sobrescreve o slot |
| `remove_linha` | Zera o slot e conta mais um slot apagado |
| `chave_do_indice` | `id + 2^31` (para aceitar números negativos) |

**`source/executor.py`**: `_acha_linhas` (usa o índice quando dá), `_executa_insert`, `_executa_delete` e `_executa_update`.

## Limitações

- O `WHERE` aceita **uma** condição (sem `AND` e `OR`). Só `WHERE primeira_coluna = valor` usa o índice; os outros leem a tabela toda.
- Não dá para mudar a primeira coluna de várias linhas com um `UPDATE` só.
- Só a **primeira** coluna pode ter índice, e só se for `INT`.
- Uma página de dados que fica totalmente vazia continua na fila da tabela (os slots são reaproveitados, mas a página não é devolvida).
- A lista de páginas livres do índice guarda até 1020 páginas; passando disso, as que sobram simplesmente não são reaproveitadas.
- Se o programa cair no meio de um comando, o arquivo pode ficar inconsistente (um `DELETE` mexe em várias páginas). Isso só se resolve com transações e log (M6/M7).