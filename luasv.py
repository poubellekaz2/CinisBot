"""Lecture d'un fichier SavedVariables de WoW (table Lua littérale) en objets Python."""

from __future__ import annotations


class LuaParseError(ValueError):
    pass


_ESCAPES = {ord("n"): 10, ord("t"): 9, ord("r"): 13, ord("a"): 7, ord("b"): 8,
            ord("f"): 12, ord("v"): 11, ord("\\"): 92, ord('"'): 34, ord("'"): 39, ord("\n"): 10}


class _Parser:
    def __init__(self, data: bytes):
        self.s = data
        self.i = 0
        self.n = len(data)

    # --- espaces et commentaires -------------------------------------------------
    def skip(self):
        s, n = self.s, self.n
        while self.i < n:
            c = s[self.i]
            if c in b" \t\r\n":
                self.i += 1
            elif s.startswith(b"--", self.i):
                if s.startswith(b"--[[", self.i):
                    end = s.find(b"]]", self.i)
                    self.i = n if end < 0 else end + 2
                else:
                    end = s.find(b"\n", self.i)
                    self.i = n if end < 0 else end + 1
            else:
                break

    def peek(self) -> int:
        self.skip()
        return self.s[self.i] if self.i < self.n else -1

    def expect(self, ch: bytes):
        self.skip()
        if not self.s.startswith(ch, self.i):
            raise LuaParseError(f"attendu {ch!r} à l'octet {self.i}")
        self.i += len(ch)

    # --- valeurs ---------------------------------------------------------------
    def string(self) -> str:
        q = self.s[self.i]
        self.i += 1
        out = bytearray()
        s = self.s
        while True:
            if self.i >= self.n:
                raise LuaParseError("chaîne non terminée")
            c = s[self.i]
            if c == q:
                self.i += 1
                break
            if c == 92:  # backslash
                nxt = s[self.i + 1]
                if 48 <= nxt <= 57:
                    j, num = self.i + 1, 0
                    while j < self.n and j < self.i + 4 and 48 <= s[j] <= 57:
                        num = num * 10 + s[j] - 48
                        j += 1
                    out.append(num & 0xFF)
                    self.i = j
                    continue
                out.append(_ESCAPES.get(nxt, nxt))
                self.i += 2
                continue
            out.append(c)
            self.i += 1
        return out.decode("utf-8", errors="replace")

    def number(self):
        j = self.i
        s = self.s
        while j < self.n and (s[j:j + 1].isalnum() or s[j] in b".-+"):
            j += 1
        tok = s[self.i:j].decode()
        self.i = j
        try:
            if tok.lower().startswith(("0x", "-0x")):
                return int(tok, 16)
            if any(ch in tok for ch in ".eE") and not tok.lower().startswith("0x"):
                f = float(tok)
                return f
            return int(tok)
        except ValueError:
            if tok in ("inf", "-inf", "nan"):
                return float(tok)
            raise LuaParseError(f"nombre invalide {tok!r}")

    def word(self) -> str:
        j = self.i
        s = self.s
        while j < self.n and (s[j:j + 1].isalnum() or s[j] == 95):
            j += 1
        tok = s[self.i:j].decode()
        self.i = j
        return tok

    def value(self):
        c = self.peek()
        if c == ord("{"):
            return self.table()
        if c in (ord('"'), ord("'")):
            return self.string()
        if c == ord("-") or 48 <= c <= 57 or c == ord("."):
            return self.number()
        w = self.word()
        if w == "true":
            return True
        if w == "false":
            return False
        if w == "nil":
            return None
        raise LuaParseError(f"valeur inattendue {w!r} à l'octet {self.i}")

    def table(self):
        self.expect(b"{")
        d: dict = {}
        auto = 1
        while True:
            c = self.peek()
            if c == ord("}"):
                self.i += 1
                break
            if c == ord("["):
                self.i += 1
                key = self.value()
                self.expect(b"]")
                self.expect(b"=")
                d[key] = self.value()
            else:
                start = self.i
                if c == ord("_") or (0 <= c < 128 and chr(c).isalpha()):
                    w = self.word()
                    if self.peek() == ord("="):
                        self.i += 1
                        d[w] = self.value()
                    else:
                        self.i = start
                        d[auto] = self.value()
                        auto += 1
                else:
                    d[auto] = self.value()
                    auto += 1
            c = self.peek()
            if c in (ord(","), ord(";")):
                self.i += 1
        # tableau pur 1..n -> liste
        if d and all(isinstance(k, int) for k in d) and set(d) == set(range(1, len(d) + 1)):
            return [d[k] for k in range(1, len(d) + 1)]
        return d

    def chunk(self) -> dict:
        out = {}
        while self.peek() != -1:
            name = self.word()
            if not name:
                raise LuaParseError(f"nom de variable attendu à l'octet {self.i}")
            self.expect(b"=")
            out[name] = self.value()
        return out


def load_savedvariables(path) -> dict:
    """Renvoie {nom_de_variable: valeur} pour un fichier SavedVariables."""
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return _Parser(data).chunk()
