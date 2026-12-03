-- Exemplo de UPDATE e DELETE no MiniDB.
-- Rodar com:  python minidb.py dados.db delete_update.sql

CREATE TABLE aluno (id INT, matricula INT, nome CHAR(20));

INSERT INTO aluno VALUES (1, 20260001, 'Ana');
INSERT INTO aluno VALUES (2, 20260002, 'Bruno');
INSERT INTO aluno VALUES (3, 20260003, 'Carla');
INSERT INTO aluno VALUES (4, 20260004, 'Davi');

-- UPDATE: muda uma coluna de uma linha
UPDATE aluno SET nome = 'Ana Maria' WHERE id = 1;

-- UPDATE: muda duas colunas de uma vez
UPDATE aluno SET matricula = 20269999, nome = 'Bruno Silva' WHERE id = 2;

-- DELETE: apaga uma linha
DELETE FROM aluno WHERE id = 3;

SELECT * FROM aluno;

-- Chave repetida: dá erro e nada muda
UPDATE aluno SET id = 4 WHERE id = 1;
INSERT INTO aluno VALUES (2, 1, 'Repetido');

-- DELETE sem WHERE apaga tudo
DELETE FROM aluno;
SELECT * FROM aluno;