# MiniDB — um banco de dados feito do zero em Python 

## Discente Edimax Bastos 

Projeto da disciplina de **Banco de Dados II**. A ideia é entender como um banco de dados funciona "por dentro", construindo um pedacinho de cada vez.

---

## O que já está pronto

| Módulo | O que faz | Status |
|--------|-----------|--------|
| **M1** | Guarda e lê dados em um arquivo, dividido em páginas de 4096 bytes | Pronto |
| **M2** | Cache na memória (Buffer Pool) para não ler o disco toda hora | Pronto |
| **M3** | Índice em Árvore B+: acha um registro pelo id sem ler a tabela inteira | Pronto |
| **M4** | Comandos SQL (`CREATE TABLE`, `INSERT`, `SELECT`) e catálogo de tabelas | Pronto |
| M5 | Execução das consultas | A fazer |
| M6 | Transações (`BEGIN`, `COMMIT`, `ROLLBACK`) | A fazer |
| M7 | Recuperação de falhas (log WAL) | A fazer |
| **Extra** | Remoção e atualização: `DELETE` e `UPDATE`, com fusão e redistribuição na árvore B+ | Pronto |

---

## Como funciona 

### M1 — Páginas

O banco não guarda os dados "soltos" no arquivo. O arquivo é dividido em **páginas**, que são blocos de tamanho fixo: **4096 bytes** (4 KB).

Pense num caderno: cada folha é uma página. Para achar uma informação, você vai direto na folha certa, sem precisar ler o caderno inteiro.

```text
Arquivo:  | Página 0 | Página 1 | Página 2 | Página 3 | ...
            4096 B     4096 B     4096 B     4096 B
```

Dentro de cada página:

```text
| cabeçalho (16 bytes) | slot 0 (8 bytes) | slot 1 (8 bytes) | slot 2 ... |
```

- **Cabeçalho**: 16 bytes reservados no começo. (Por enquanto estão reservados, mas ainda não guardam nada.)
- **Slot**: um "espacinho" para um registro. Cada registro tem **8 bytes**: o `id` (4 bytes) e a `matrícula` (4 bytes).
- Cabem **510 registros** por página: (4096 − 16) ÷ 8 = 510.

**Em que byte do arquivo começa um registro?**

```text
byte = (página × 4096) + 16 + (slot × 8)
```

Exemplo: slot 0 da página 2 → `2 × 4096 + 16 + 0 × 8` = **8208**.

### M2 — Cache (Buffer Pool)

Ler do disco é **lento**; ler da memória RAM é **rápido**. Então o cache guarda algumas páginas na memória:

- **Hit** (acerto): a página já estava no cache. Rápido!
- **Miss** (falha): a página não estava, então foi buscada no disco.
- **LRU** (*Least Recently Used*, "menos usada recentemente"): quando o cache enche, sai a página que está há mais tempo sem ser usada.
- **Página suja (dirty)**: página que foi alterada na memória, mas ainda não foi gravada no disco. Quando uma página suja sai do cache, ela é gravada antes, para não perdermos nada.

### M3 — Árvore B+ (índice)

Sem índice, achar o aluno de `id = 42` exigiria olhar registro por registro. O **índice** é como o sumário de um livro: você vai direto onde a informação está.

A **árvore B+** guarda pares **chave -> (página, slot)**. Para buscar, ela "desce" da raiz até uma folha, lendo um nó por nível:

```text
            [ 30 ]                  <- raiz (nó interno: só diz por onde descer)
           /      \
  [10, 20]  -->  [30, 40]           <- folhas (guardam as chaves de verdade)
```

- **Nó = página:** cada nó da árvore é uma página de 4096 bytes do arquivo de índice, lida e gravada pelo cache (M2).
- **Folha:** guarda chaves e a posição de cada registro. As folhas são ligadas em fila, então dá para percorrer tudo em ordem.
- **Nó interno:** guarda chaves "guia" e os filhos.
- **Divisão:** quando um nó passa do máximo de chaves, ele se divide em dois e uma chave sobe para o nó de cima. Se a raiz dividir, a árvore ganha um nível.
- No M3 **não havia remoção** (ela veio depois, veja o "Extra" abaixo) e uma chave repetida dá erro.

Como o nó é desenhado dentro da página está em `notes.md` e `notes/M3.md`.

### M4 — SQL: tokenizador, parser e catálogo

Até o M3 o banco só guardava números. Agora ele **entende comandos SQL**:

```sql
CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));
INSERT INTO aluno VALUES (1, 20260001, 'Ana');
SELECT * FROM aluno;
```

Para entender um comando, o banco o faz passar por 4 passos, como uma linha de montagem:

```text
texto -> 1. Tokenizador -> 2. Parser -> 3. Análise semântica -> 4. Execução
```

1. **Tokenizador:** quebra o texto em peças (tokens): palavras do SQL, nomes, números, textos entre aspas e símbolos. Se faltar uma aspa para fechar, ele avisa.
2. **Parser:** confere se as peças estão na ordem certa e monta a **árvore sintática** (um objeto com as partes do comando). `SELECT FROM` sem nada no meio, por exemplo, é recusado aqui.
3. **Análise semântica:** confere se o comando faz sentido: a tabela existe? a coluna existe? o valor tem o tipo certo? Quem responde é o **catálogo**.
4. **Execução:** faz o que o comando pede (um `if` para cada tipo de comando).

O **catálogo** é a lista de tabelas. Fica **na página 1 do arquivo** e é relido toda vez que o arquivo é aberto, por isso as tabelas continuam lá quando outro processo abre o banco. Uma tabela que não existe é recusada **antes** de tocar nos dados.

```text
Arquivo do banco:  | Página 0           | Página 1 | Página 2, 3, ... |
                     cabeçalho do         catálogo   dados das tabelas
                     arquivo (MDB1)
```

- Tipos de coluna: `INT` (4 bytes) e `CHAR(n)` (texto de até n bytes).
- `SELECT *` aceita um `WHERE` simples, como `WHERE id = 2` (operadores `=`, `<>`, `<`, `<=`, `>`, `>=`).
- Nomes e palavras do SQL não diferenciam maiúsculas de minúsculas.
- Erros aparecem como `ERRO: ...` e o programa continua com o próximo comando.
- O `WHERE` lê a tabela toda, exceto `WHERE primeira_coluna = valor`, que usa o índice B+ (veja o "Extra" abaixo).

Como o catálogo e as linhas são desenhados nas páginas está em `notes.md` e `notes/M4.md`.

### Extra — DELETE, UPDATE e remoção na árvore B+

Além de guardar e ler, o banco agora **apaga** e **muda** linhas:

```sql
UPDATE aluno SET nome = 'Ana Maria' WHERE id = 1;
DELETE FROM aluno WHERE id = 3;
```

A resposta é `OK n`, com `n` sendo a quantidade de linhas afetadas.

O mais importante: para o `DELETE` fazer a **árvore B+ (M3)** trabalhar, as tabelas passaram a ter **índice**. Se a primeira coluna da tabela é `INT`, o banco cria uma árvore B+ que guarda `valor -> (página, slot)`. Por isso essa coluna não pode se repetir, e `WHERE primeira_coluna = valor` acha a linha descendo pela árvore, sem ler a tabela toda.

Quando uma chave sai da árvore, um nó pode ficar com chaves de menos (abaixo da metade do máximo). A árvore se conserta de dois jeitos:

- **Redistribuição:** o nó pequeno **pega emprestada** uma chave de um nó vizinho que tem de sobra.
- **Fusão:** se os vizinhos também estão no mínimo, dois nós **viram um só**. Isso tira uma chave do nó de cima, e o conserto pode subir até a raiz (a árvore perde um nível).

```text
Antes:   [30]               Remove 10 (redistribuição):    [40]
        /    \                                            /    \
  [10,20]  [30,40,50]                                [20,30]  [40,50]

Antes:   [30]               Remove 50 e 40 (fusão):        [10,20,30]
        /    \                                             (a árvore voltou a ter só a raiz)
  [10,20]  [30,40,50]
```

- `UPDATE` em coluna comum só troca o valor na linha. Na coluna do índice, ele tira a chave antiga e coloca a nova.
- Apagar uma linha só **marca o slot como apagado**; o espaço é reaproveitado pelos próximos `INSERT`.
- O formato do arquivo mudou (versão 2): um `.db` criado no M4 é recusado com uma mensagem pedindo para criar um novo.

Os desenhos de cada caso (empréstimo e fusão em folhas e em nós internos) estão em `notes/DELETE_UPDATE.md`.

---

## Estrutura das pastas

```text
Mini-DB/
├── source/              # O código do banco
│   ├── __init__.py
│   ├── storage.py       # M1: páginas, arquivo e registros
│   ├── cache.py         # M2: cache de páginas
│   ├── btree.py         # M3: índice em Árvore B+
│   ├── erros.py         # M4: o erro usado nos comandos SQL
│   ├── tokenizador.py   # M4: quebra o texto em peças (tokens)
│   ├── parser.py        # M4: confere a ordem e monta a árvore sintática (inclui UPDATE e DELETE)
│   ├── catalogo.py      # M4: lista de tabelas (página 1 do arquivo)
│   ├── semantica.py     # M4: confere se o comando faz sentido
│   ├── tabela.py        # M4: grava, lê, atualiza e apaga linhas nas páginas de dados
│   └── executor.py      # M4: junta tudo e roda os comandos
├── tests/               # Testes automáticos
│   ├── test_registro.py
│   ├── test_storage.py
│   ├── test_cache.py
│   ├── test_btree.py
│   ├── test_tokenizador.py
│   ├── test_parser.py
│   ├── test_executor.py
│   ├── test_delete_update.py
│   └── test_cli.py
├── notes/               # Anotações de cada módulo
│   ├── M1.md
│   ├── M2.md
│   ├── M3.md
│   ├── M4.md
│   └── DELETE_UPDATE.md
├── data/                # Arquivos .db criados pela demonstração
├── minidb.py            # Programa que roda comandos SQL no arquivo do banco
├── demo.py              # Demonstração dos módulos M1 a M4 (é só rodar)
├── consultas.sql        # Exemplo de comandos SQL (CREATE, INSERT, SELECT)
├── delete_update.sql    # Exemplo de UPDATE e DELETE
├── notes.md             # Respostas dos módulos (bytes, nó da árvore, catálogo)
└── README.md            # Este arquivo
```

---

## Como rodar

Precisa do **Python 3.10 ou mais novo**. Abra o terminal dentro da pasta `Mini-DB`.

**Usar o banco com comandos SQL** (M4): crie um arquivo de texto com os comandos (o `consultas.sql` já é um exemplo) e rode:

```bash
python minidb.py dados.db consultas.sql
```

Resultado:

```text
OK
OK 1
OK 1
1|20260001|Ana
2|20260002|Bruno
(2 linhas)
2|20260002|Bruno
(1 linha)
```

Rode de novo só com um `SELECT` e as linhas continuam lá, porque estão gravadas no `dados.db`.

Para ver `UPDATE` e `DELETE`, use outro arquivo de banco (o `dados.db` acima já tem a tabela `aluno`):

```bash
python minidb.py outro.db delete_update.sql
```

Outros jeitos de dar os comandos:

```bash
python minidb.py dados.db < consultas.sql    # cmd (Windows), Linux e Mac. No PowerShell o "<" não funciona
python minidb.py dados.db                    # modo interativo: digite os comandos (Ctrl+Z e Enter no Windows, ou Ctrl+D, para sair)
```

Se o arquivo `dados.db` não existe, ele é criado.

**Demonstração** (mostra os módulos M1 a M4 funcionando, passo a passo):

```bash
python demo.py
```

**Testes** (conferem se tudo continua funcionando):

```bash
python -m unittest discover -s tests -t . -v
```

Se você tiver o `pytest` instalado, também funciona:

```bash
pytest tests -v
```

---

## Exemplo de uso no código

```python
from source import DiskStorage, BufferPool, BPlusTree, grava_registro_slot, le_registro_slot

# M1: gravar e ler um registro
disco = DiskStorage("data/meu_banco.db")
grava_registro_slot(disco, 2, 0, 42, 2026100)    # página 2, slot 0: id=42, matrícula=2026100
print(le_registro_slot(disco, 2, 0))              # (42, 2026100)

# M2: usar o cache
cache = BufferPool(disco, capacidade=4)
pagina = cache.get_page(0)       # busca a página 0 (do disco ou da memória)
pagina[0:3] = b"abc"             # altera na memória
cache.mark_dirty(0)              # avisa que ela foi alterada
cache.close()                    # grava tudo e fecha o arquivo

# M3: usar o índice (cada índice tem o seu próprio arquivo)
indice = BPlusTree(BufferPool(DiskStorage("data/meu_indice.db"), capacidade=8))
indice.inserir(42, 2, 0)         # o aluno 42 está na página 2, slot 0 da tabela
print(indice.buscar(42))         # (2, 0)
print(indice.buscar(99))         # None (não existe)
indice.fecha()

# M4: rodar comandos SQL
from source import MiniDB

with MiniDB("data/meu_banco_sql.db") as banco:
    banco.executa("CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));")
    banco.executa("INSERT INTO aluno VALUES (1, 20260001, 'Ana');")
    print(banco.executa("SELECT * FROM aluno;"))    # ['1|20260001|Ana', '(1 linha)']  (num arquivo novo)
```

---

## Dicionário rápido

| Palavra | Significa |
|---------|-----------|
| **Página** | Bloco de 4096 bytes do arquivo |
| **Slot** | Espaço de um registro dentro da página |
| **Offset / deslocamento** | Posição (em bytes) a partir do começo do arquivo |
| **Registro / tupla** | Uma "linha" de dados (aqui: id + matrícula) |
| **Little-endian** | Jeito de guardar números em que o byte menos importante vem primeiro |
| **fsync** | Comando que força o sistema a gravar de verdade no disco |
| **Cache** | Cópia na memória de dados que estão no disco |
| **Índice** | Estrutura que ajuda a achar um registro sem varrer a tabela toda |
| **Chave** | O valor usado para buscar (aqui, o `id` do aluno) |
| **Nó** | Uma "caixinha" da árvore; aqui, cada nó ocupa uma página |
| **Folha** | Nó do final da árvore, onde ficam as chaves e as posições dos registros |
| **Raiz** | Nó do topo da árvore, por onde toda busca começa |
| **Divisão (split)** | Quando um nó enche demais e é partido em dois |
| **SQL** | Linguagem para pedir coisas ao banco (`CREATE TABLE`, `INSERT`, `SELECT`) |
| **Token** | Uma peça do comando: palavra, nome, número, texto ou símbolo |
| **Tokenizador** | Quem quebra o texto do comando em tokens |
| **Parser** | Quem confere se os tokens estão na ordem certa |
| **Árvore sintática** | Objeto que guarda as partes do comando já separadas |
| **Análise semântica** | Conferir se o comando faz sentido (tabela, coluna e tipos corretos) |
| **Catálogo** | Lista de tabelas do banco (nomes, colunas e onde ficam os dados) |
| **Underflow** | Quando um nó da árvore fica com chaves de menos depois de uma remoção |
| **Redistribuição** | O nó pequeno pega uma chave emprestada de um vizinho que tem de sobra |
| **Fusão (merge)** | Dois nós vizinhos viram um só (quando nenhum tem chave de sobra) |
| **Slot apagado** | Espaço de uma linha apagada na página, marcado para ser reaproveitado |
