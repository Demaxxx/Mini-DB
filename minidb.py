"""MiniDB - programa de linha de comando.

Lê comandos SQL (CREATE TABLE, INSERT, SELECT) e roda no arquivo do banco.

Jeitos de usar:

    python minidb.py dados.db                       -> modo interativo (digite os comandos; ^Z/^D sai)
    python minidb.py dados.db < consultas.sql       -> lê os comandos de um arquivo (cmd, Linux, Mac)
    python minidb.py dados.db consultas.sql         -> o mesmo, funciona em qualquer terminal

Se o arquivo do banco não existe, ele é criado. As tabelas e linhas ficam
gravadas nele: outro processo que abrir o mesmo arquivo vê tudo de volta.

(As demonstrações dos módulos M1 a M4 estão em demo.py.)
"""

import sys

from source import MiniDB, divide_em_comandos


def mostra(linhas):
    for linha in linhas:
        print(linha)


def le_e_executa(banco, entrada, interativo):
    """Lê a entrada linha por linha e roda cada comando assim que ele termina em ';'."""
    pendente = ""        # texto lido que ainda não formou um comando completo

    while True:
        if interativo:
            print("minidb> " if not pendente.strip() else "    ...> ", end="", flush=True)

        linha = entrada.readline()
        if linha == "":                  # acabou a entrada (arquivo terminou ou ^D)
            break

        pendente += linha
        completos, pendente = divide_em_comandos(pendente)
        for comando in completos:
            mostra(banco.executa(comando))

    # Sobrou um comando sem ";" no final? Roda mesmo assim.
    if pendente.strip():
        mostra(banco.executa(pendente))


def main(argumentos):
    if len(argumentos) not in (2, 3):
        print("Uso: python minidb.py ARQUIVO_DO_BANCO [ARQUIVO_COM_COMANDOS.sql]")
        return 2

    # Não deixa o programa "quebrar" se algum símbolo não existir na tela do terminal
    sys.stdout.reconfigure(errors="replace")

    try:
        banco = MiniDB(argumentos[1])
    except (ValueError, OSError) as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1

    try:
        if len(argumentos) == 3:
            # Comandos vindos de um arquivo .sql (lido em UTF-8)
            with open(argumentos[2], encoding="utf-8-sig") as arquivo:
                le_e_executa(banco, arquivo, interativo=False)
        else:
            interativo = sys.stdin.isatty()
            if not interativo:
                sys.stdin.reconfigure(encoding="utf-8-sig")   # entrada redirecionada: UTF-8
            le_e_executa(banco, sys.stdin, interativo)
    except OSError as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    finally:
        banco.fecha()            # sempre grava tudo no disco ao sair

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
