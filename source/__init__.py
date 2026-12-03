"""Pacote do MiniDB: M1 (storage.py), M2 (cache.py), M3 (btree.py), M4 (SQL) e remoção/atualização."""

from .storage import (
    PAGE_SIZE,
    HEADER_SIZE,
    RECORD_SIZE,
    SLOTS_POR_PAGINA,
    DiskStorage,
    Pager,
    calcula_deslocamento,
    serializa_registro,
    desserializa_registro,
    grava_registro_slot,
    le_registro_slot,
)
from .cache import BufferPool, PageCache
from .btree import BPlusTree, MAX_CHAVES
from .erros import ErroSQL
from .tokenizador import tokeniza, divide_em_comandos
from .parser import parseia, CriaTabela, Insere, Seleciona, Deleta, Atualiza, Atribuicao, Condicao
from .catalogo import Catalogo, Tabela, Coluna
from .semantica import analisa
from .executor import MiniDB
