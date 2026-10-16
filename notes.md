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
- Dá para ver isso rodando `python minidb.py`: ele mostra os bytes em hexadecimal.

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
- Teste na demonstração (`python minidb.py`): 1200 alunos gravados na tabela e indexados; a busca do id 842 volta `(página 0, slot 391)`, e o registro lido nesse lugar é mesmo o do id 842. Depois de fechar e abrir o índice de novo, a busca continua dando o mesmo resultado.

Mais detalhes em `notes/M3.md`.

