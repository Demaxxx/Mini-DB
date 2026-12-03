# Anotações — MiniDB

## Pergunta (M1)

> Páginas de 4096 bytes, cabeçalho de 16 bytes e registros de 8 bytes.
> **Em qual byte do arquivo começa o registro do slot 0 da página 2?**

## Resposta

**Byte 8208.** O registro ocupa do byte 8208 até o byte 8215 (são 8 bytes).

## Como chegar nesse número

1. **Onde começa a página 2?**
   A contagem começa do zero: antes da página 2 existem a página 0 e a página 1.
   `2 × 4096 = 8192`

2. **Pular o cabeçalho.**
   Os primeiros 16 bytes da página são o cabeçalho.
   `8192 + 16 = 8208`

3. **Pular os registros anteriores.**
   O slot 0 é o primeiro, então não tem nenhum registro antes dele.
   `0 × 8 = 0`

4. **Somar tudo.**
   `8192 + 16 + 0 = 8208`

Fórmula geral (está na função `calcula_deslocamento(pagina, slot)`):

```text
byte = (pagina × 4096) + 16 + (slot × 8)
```

## Desenho da página 2

```text
Byte do arquivo:  8192          8208        8216        8224           12287
                   |            |           |           |               |
                   [ cabeçalho ][ slot 0   ][ slot 1   ][ slot 2 ... vazio ]
                     16 bytes     8 bytes     8 bytes
                                  ^
                                  aqui começa o registro (id + matrícula)
```

## Teste feito

- Gravei o registro `id = 42` e `matrícula = 2026100` no slot 0 da página 2.
- Fechei o arquivo e abri de novo (como se o programa tivesse reiniciado).
- Li os bytes 8208 a 8215 e o resultado foi o mesmo registro. Funcionou.
- Dá para ver isso rodando `python demo.py`: ele mostra os bytes em hexadecimal.

## M2 — Cache, em resumo

- O `BufferPool` fica entre o programa e o disco e guarda até **8 páginas** na memória (esse é o padrão).
- **Hit**: a página já estava na memória. **Miss**: precisou buscar no disco.
- Quando o cache enche, sai a página **menos usada recentemente** (LRU).
- Se essa página tinha sido alterada ("suja"), ela é gravada no disco antes de sair.
- `flush()` grava todas as páginas sujas. `close()` faz o flush e fecha o arquivo.

Mais detalhes em `notes/M1.md` e `notes/M2.md`.

## M3 — Árvore B+, em resumo

- A árvore guarda **chave (id) -> (página, slot)** em um arquivo próprio, o índice. Dado um id, ela devolve onde o registro está sem ler a tabela inteira.
- **Como representamos um nó dentro da página:** cada nó é **uma página de 4096 bytes** do arquivo de índice.
  - A página 0 é a "meta": assinatura `BPT1`, número da página da raiz e máximo de chaves por nó.
  - Todo nó começa com o cabeçalho de 16 bytes: tipo (1 = folha, 2 = interno), quantidade de chaves e, nas folhas, a página da próxima folha.
  - **Folha:** depois do cabeçalho vêm entradas de 12 bytes: `chave | página | slot`. Cabem 340 por folha.
  - **Nó interno:** depois do cabeçalho vêm o filho 0 (4 bytes) e pares `chave | filho` de 8 bytes. N chaves têm N + 1 filhos.
- Para mexer no nó, a página é transformada em um objeto `No` (listas do Python) e depois gravada de volta em bytes.
- **Busca:** desce da raiz até a folha, um nó por nível (`buscar`).
- **Inserção:** coloca na folha certa. Se o nó passa do máximo de chaves, ele **divide**: a metade da direita vai para uma página nova e uma chave sobe para o nó de cima. Se a raiz dividir, nasce uma raiz nova e a árvore ganha um nível. Na folha a chave sobe **copiada**; no nó interno ela sobe **de vez**.
- Chave repetida dá erro. Não existe remoção neste módulo.
- Teste na demonstração (`python demo.py`): 1200 alunos gravados na tabela e indexados; a busca do id 842 volta `(página 0, slot 391)`, e o registro lido nesse lugar é mesmo o do id 842. Depois de fechar e abrir o índice de novo, a busca continua dando o mesmo resultado.

Mais detalhes em `notes/M3.md`.

## M4 — SQL, em resumo

- O banco agora entende `CREATE TABLE`, `INSERT` e `SELECT *` (com `WHERE`). O caminho de um comando tem 4 passos: **tokenizador** (quebra o texto em peças), **parser** (confere a ordem e monta a árvore sintática), **análise semântica** (a tabela e as colunas existem? o tipo bate?) e **execução** (um `if` por comando).
- O **catálogo** (lista de tabelas) fica **na página 1** do arquivo e é relido ao abrir. Uma tabela que não existe é recusada **antes** de tocar nos dados.
- **Como o arquivo é organizado:** página 0 = cabeçalho (assinatura `MDB1`, tamanho da página, versão); página 1 = catálogo; página 2 em diante = dados das tabelas.
- **Catálogo (página 1):** a quantidade de tabelas e uma ficha de tamanho fixo por tabela: nome (32 bytes), quantidade de colunas, primeira página de dados, página meta do índice e até 8 colunas (nome, tipo e tamanho). Cabem 13 tabelas.
- **Linhas:** cada tabela é uma fila de páginas ligadas. O slot de uma linha tem tamanho fixo: 1 byte de "ativa" (1 = tem linha, 0 = apagada), `INT` ocupa 4 bytes e `CHAR(n)` ocupa n bytes (texto em UTF-8 com zeros no final). Na tabela `aluno (id INT, matricula INT, nome CHAR(20))` cada slot tem 29 bytes e cabem 140 por página.
- O `;` não é obrigatório no último comando. Nomes e palavras reservadas não diferenciam maiúsculas de minúsculas. Erros mostram a mensagem e o programa segue para o próximo comando.
- Cada `CREATE`, `INSERT`, `UPDATE` e `DELETE` já grava no disco, então os dados estão no arquivo quando outro processo abre o banco.
- Teste da meta do M4 (`python minidb.py dados.db consultas.sql`): o `CREATE` e os dois `INSERT` respondem `OK`, `OK 1` e `OK 1`; em outro processo, o `SELECT` devolve `1|20260001|Ana`, `2|20260002|Bruno` e `(2 linhas)`.
- O `WHERE` filtra lendo a tabela toda, exceto `WHERE primeira_coluna = valor`, que usa o índice B+ (veja a seção abaixo).

Mais detalhes em `notes/M4.md`.

## Extra — DELETE, UPDATE e remoção na árvore B+, em resumo

- Comandos novos: `DELETE FROM tabela [WHERE ...]` e `UPDATE tabela SET coluna = valor [, ...] [WHERE ...]`. A resposta é `OK n` (n = linhas afetadas).
- Para a árvore B+ ser usada de verdade, **toda tabela cuja primeira coluna é `INT` ganha um índice** (uma árvore B+ dentro do arquivo do banco): `valor da coluna -> (página, slot)`. Por isso essa coluna não pode se repetir. `WHERE primeira_coluna = valor` usa o índice.
- **DELETE:** acha as linhas, zera o slot de cada uma (o byte "ativa" vira 0; o slot é reaproveitado depois) e tira a chave do índice com `BPlusTree.remover`.
- **Remoção na árvore:** todo nó que não é a raiz precisa ter pelo menos `max_chaves ÷ 2` chaves. Se um nó fica abaixo disso (underflow), o pai conserta:
  1. **Redistribuição:** se um vizinho tem chave de sobra (primeiro o da esquerda, depois o da direita), o nó pega uma emprestada. Na folha a chave guia do pai é atualizada; no nó interno a chave gira pelo pai (a do pai desce e a do vizinho sobe).
  2. **Fusão:** se os vizinhos estão no mínimo, o nó e um vizinho viram um só. A chave guia sai do pai (no nó interno, ela desce para o meio dos dois).
  3. A fusão tira uma chave do pai, que pode ficar pequeno também: o conserto **sobe até a raiz**. Se a raiz (interna) fica sem chaves, o único filho vira a raiz e a árvore perde um nível.
- A página do nó que foi absorvido vai para uma **lista de páginas livres** (na página meta do índice) e é reaproveitada pelas próximas divisões.
- **UPDATE:** em coluna comum, só sobrescreve o slot (o índice não muda). Na coluna do índice, tira a chave antiga e coloca a nova (a linha fica no mesmo slot). Valor repetido, ou mudar a chave de várias linhas de uma vez, dá erro, e tudo é conferido antes de mexer em qualquer linha.
- O formato do arquivo mudou (versão 2). Um `.db` antigo do M4 é recusado com mensagem clara: é só criar outro.
- Teste na demonstração (`python demo.py`): 12 linhas indexadas com nós de até 4 chaves. `DELETE ... WHERE id = 80` e depois `id = 70` fazem 1 redistribuição cada; `DELETE ... WHERE id <= 60` faz 3 fusões; e o último `DELETE` funde mais uma vez e a árvore volta a ter só a raiz (altura 1). Depois de fechar e abrir o banco, o resultado é o mesmo.

Mais detalhes, com desenhos de cada caso, em `notes/DELETE_UPDATE.md`.

