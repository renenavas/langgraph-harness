from pathlib import Path

import pytest

from langgraph_harness.tools import (
    EditFileTool,
    GlobTool,
    ReadFileTool,
    SearchInFileTool,
    WriteFileTool,
)


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    f = tmp_path / "sample.txt"
    f.write_text("linea uno\nlinea dos\nlinea tres\n", encoding="utf-8")
    return f


def test_read_full(sample):
    out = ReadFileTool().invoke({"file_path": str(sample)})
    assert "linea uno" in out
    assert "de 3]" in out


def test_read_range(sample):
    out = ReadFileTool().invoke({"file_path": str(sample), "start_line": 2, "end_line": 2})
    assert "linea dos" in out
    assert "linea uno" not in out


def test_read_missing():
    out = ReadFileTool().invoke({"file_path": "/no/existe.txt"})
    assert out.startswith("ERROR:")


def test_read_start_beyond_eof(sample):
    out = ReadFileTool().invoke({"file_path": str(sample), "start_line": 99})
    assert "supera el total" in out


def test_write_creates(tmp_path):
    target = tmp_path / "nuevo.txt"
    out = WriteFileTool().invoke({"file_path": str(target), "content": "hola\n"})
    assert "creado" in out
    assert target.read_text() == "hola\n"


def test_write_overwrites(sample):
    out = WriteFileTool().invoke({"file_path": str(sample), "content": "nuevo\n"})
    assert "sobreescrito" in out


def test_edit_replaces(sample):
    out = EditFileTool().invoke({
        "file_path": str(sample),
        "old_string": "linea dos",
        "new_string": "LINEA DOS",
    })
    assert "1 reemplazo" in out
    assert "LINEA DOS" in sample.read_text()


def test_edit_ambiguous(tmp_path):
    f = tmp_path / "dup.txt"
    f.write_text("x\nx\n", encoding="utf-8")
    out = EditFileTool().invoke({"file_path": str(f), "old_string": "x", "new_string": "y"})
    assert "ambiguo" in out
    assert f.read_text() == "x\nx\n"  # no tocó nada


def test_edit_replace_all(tmp_path):
    f = tmp_path / "dup.txt"
    f.write_text("x\nx\nx\n", encoding="utf-8")
    out = EditFileTool().invoke({
        "file_path": str(f),
        "old_string": "x",
        "new_string": "y",
        "replace_all": True,
    })
    assert "3 reemplazo" in out
    assert f.read_text() == "y\ny\ny\n"


def test_edit_not_found(sample):
    out = EditFileTool().invoke({
        "file_path": str(sample),
        "old_string": "no esta",
        "new_string": "z",
    })
    assert "no encontrado" in out


def test_edit_insert(sample):
    out = EditFileTool().invoke({
        "file_path": str(sample),
        "old_string": "linea uno\nlinea dos",
        "new_string": "linea uno\nlinea NUEVA\nlinea dos",
    })
    assert "1 reemplazo" in out
    assert "linea NUEVA" in sample.read_text()


def test_search_finds(sample):
    out = SearchInFileTool().invoke({"path": str(sample), "pattern": "dos"})
    assert "linea dos" in out


def test_search_not_found(sample):
    out = SearchInFileTool().invoke({"path": str(sample), "pattern": "zzz"})
    assert "No se encontró" in out


@pytest.mark.parametrize("pattern,use_regex", [("--flag", False), ("--fl[a]g", True)])
def test_search_pattern_starting_with_dash(tmp_path, pattern, use_regex):
    sample = tmp_path / "flags.txt"
    sample.write_text("unrelated\n--flag=value\n", encoding="utf-8")
    out = SearchInFileTool().invoke({
        "path": str(sample), "pattern": pattern,
        "use_regex": use_regex, "context_lines": 0,
    })
    assert "2:--flag=value" in out
    assert "unrelated" not in out


@pytest.mark.parametrize("filename", ["-flags.txt", "-"])
def test_search_relative_path_starting_with_dash(tmp_path, monkeypatch, filename):
    monkeypatch.chdir(tmp_path)
    Path(filename).write_text("flag=value\n", encoding="utf-8")
    out = SearchInFileTool().invoke({
        "path": filename, "pattern": "flag", "context_lines": 0,
    })
    assert "1:flag=value" in out


def test_search_recursive_in_dir(tmp_path):
    (tmp_path / "a.txt").write_text("hola mundo\n", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "b.txt").write_text("otro mundo\n", encoding="utf-8")
    out = SearchInFileTool().invoke({"path": str(tmp_path), "pattern": "mundo", "context_lines": 0})
    assert "a.txt" in out
    assert "b.txt" in out


def test_search_glob_filter(tmp_path):
    (tmp_path / "keep.py").write_text("target here\n", encoding="utf-8")
    (tmp_path / "skip.txt").write_text("target here\n", encoding="utf-8")
    out = SearchInFileTool().invoke(
        {"path": str(tmp_path), "pattern": "target", "glob": "*.py", "context_lines": 0}
    )
    assert "keep.py" in out
    assert "skip.txt" not in out


def test_glob_finds_recursive(tmp_path):
    (tmp_path / "a.py").write_text("", encoding="utf-8")
    sub = tmp_path / "pkg"
    sub.mkdir()
    (sub / "b.py").write_text("", encoding="utf-8")
    (tmp_path / "c.txt").write_text("", encoding="utf-8")
    out = GlobTool().invoke({"pattern": "**/*.py", "path": str(tmp_path)})
    assert "a.py" in out
    assert "b.py" in out
    assert "c.txt" not in out


def test_glob_no_match(tmp_path):
    out = GlobTool().invoke({"pattern": "*.rs", "path": str(tmp_path)})
    assert "No hay archivos" in out


def test_glob_bad_path():
    out = GlobTool().invoke({"pattern": "*", "path": "/no/existe/dir"})
    assert out.startswith("ERROR:")
