-- Exemplo de comandos para o MiniDB.
-- Rodar com:  python minidb.py dados.db consultas.sql

CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));

INSERT INTO aluno VALUES (1, 20260001, 'Ana');
INSERT INTO aluno VALUES (2, 20260002, 'Bruno');

SELECT * FROM aluno;
SELECT * FROM aluno WHERE id = 2;
