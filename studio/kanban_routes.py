"""Local, transactional video idea board (independent of generation APIs)."""
import sqlite3
from contextlib import closing
from uuid import UUID, uuid4
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .paths import DATA

router = APIRouter(prefix="/api/kanban")


class Idea(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    title: str = Field(min_length=1, max_length=200)
    notes: str = Field(default="", max_length=4000)
    tag_id: UUID | None = None

    @field_validator("title", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    name: str = Field(min_length=1, max_length=80)
    cards: list[Idea] = Field(default_factory=list, max_length=500)

    @field_validator("name", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class Board(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    columns: list[Column] = Field(max_length=24)

    @model_validator(mode="after")
    def validate_ids(self):
        ids = [c.id for c in self.columns]
        cards = [card for c in self.columns for card in c.cards]
        ids.extend(card.id for card in cards)
        if len(set(ids)) != len(ids):
            raise ValueError("IDs duplicados no quadro.")
        if len(cards) > 500:
            raise ValueError("O quadro aceita até 500 ideias.")
        return self


def database():
    DATA.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DATA / "kanban.sqlite3", timeout=10)


def initialize(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS tags (id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE)")
    conn.execute("CREATE TABLE IF NOT EXISTS board (id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, data TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM board WHERE id=1").fetchone() is None:
        initial = Board(revision=0, columns=[
            Column(id=uuid4(), name=name) for name in ("Ideias", "Pesquisa", "Roteiro", "Em produção", "Publicado")
        ])
        conn.execute("INSERT OR IGNORE INTO board VALUES (1, 0, ?)", (initial.model_dump_json(),))


@router.get("")
def read_board():
    with closing(database()) as conn, conn:
        initialize(conn)
        data = conn.execute("SELECT data FROM board WHERE id=1").fetchone()[0]
        return clean_board_tags(Board.model_validate_json(data), conn)


@router.put("")
def save_board(board: Board):
    with closing(database()) as conn, conn:
        initialize(conn)
        board = clean_board_tags(board, conn)
        previous = board.revision
        board.revision += 1
        changed = conn.execute(
            "UPDATE board SET revision=?, data=? WHERE id=1 AND revision=?",
            (board.revision, board.model_dump_json(), previous)
        )
        if changed.rowcount != 1:
            raise HTTPException(409, "O quadro foi alterado em outra janela. Atualize o quadro antes de tentar novamente.")
        return board


class TagName(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


def clean_board_tags(board, conn):
    valid = {row[0] for row in conn.execute("SELECT id FROM tags")}
    for column in board.columns:
        for card in column.cards:
            if card.tag_id and str(card.tag_id) not in valid:
                card.tag_id = None
    return board


@router.get("/tags")
def list_tags():
    with closing(database()) as conn, conn:
        initialize(conn)
        return [{"id": i, "name": name} for i, name in conn.execute(
            "SELECT id, name FROM tags ORDER BY normalized")]


def resolved_tag(value, tags=None):
    if not value or value == "none":
        return None
    return next((t for t in (list_tags() if tags is None else tags) if t["id"] == str(value)), None)


def validate_tag(value):
    if value == "none":
        return None
    tag = resolved_tag(value)
    if not tag:
        raise HTTPException(400, "Tag não encontrada. Atualize a lista de categorias.")
    return tag["id"]


@router.post("/tags")
def create_tag(tag: TagName):
    with closing(database()) as conn, conn:
        initialize(conn)
        id = str(uuid4())
        try:
            conn.execute("INSERT INTO tags VALUES (?, ?, ?)", (id, tag.name, tag.name.casefold()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Já existe uma tag com esse nome.")
        return {"id": id, "name": tag.name}


@router.put("/tags/{id}")
def rename_tag(id: UUID, tag: TagName):
    with closing(database()) as conn, conn:
        initialize(conn)
        try:
            changed = conn.execute("UPDATE tags SET name=?, normalized=? WHERE id=?", (tag.name, tag.name.casefold(), str(id)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Já existe uma tag com esse nome.")
        if changed.rowcount != 1:
            raise HTTPException(404, "Tag não encontrada.")
        return {"id": str(id), "name": tag.name}


@router.delete("/tags/{id}")
def delete_tag(id: UUID):
    with closing(database()) as conn, conn:
        initialize(conn)
        deleted = conn.execute("DELETE FROM tags WHERE id=?", (str(id),))
        if deleted.rowcount != 1:
            raise HTTPException(404, "Tag não encontrada.")
        # Clear existing idea assignments; bump revision to invalidate open editors.
        board = Board.model_validate_json(conn.execute("SELECT data FROM board WHERE id=1").fetchone()[0])
        clean_board_tags(board, conn)
        board.revision += 1
        conn.execute("UPDATE board SET revision=?, data=? WHERE id=1", (board.revision, board.model_dump_json()))
        return {"ok": True}
