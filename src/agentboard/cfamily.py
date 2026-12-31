"""Find functions and kernels in C, C++ and CUDA text, without a compiler.

A careful scanner, not a parser. Macros are not expanded and headers are not read, so
the result is approximate. Text whose structure is not clear gives None for the whole
file. A name or a range is never guessed. The scanner does not judge performance.
"""

import hashlib
import re
from bisect import bisect_right
from collections import Counter, namedtuple
from functools import lru_cache
from pathlib import PurePosixPath

SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cu", ".cuh"}

# `name` is qualified. `full` adds the parameters, which tells overloads apart. `kind` is
# function, kernel, or block for a macro with a body, such as TEST(Suite, Name) {…}.
Definition = namedtuple("Definition", "name full kind start end digest")

TOKEN = re.compile(
    r"""(?P<space>[ \t\f\v\n]+)
    |(?P<joined>\\\n)
    |(?P<line>//(?:[^\\\n]|\\\n|\\)*)
    |(?P<block>/\*)
    |(?P<raw>(?:u8|[uUL])?R"(?P<mark>[^()\\\s"]{0,16})\()
    |(?P<string>(?:u8|[uUL])?"(?:[^"\\\n]|\\.)*"\w*)
    |(?P<char>(?:u8|[uUL])?'(?:[^'\\\n]|\\.)+')
    |(?P<number>\.?\d(?:[eEpP][+-]|'\w|[\w.])*)
    |(?P<word>(?:[^\W\d]|\$)[\w$]*)
    |(?P<digraph><%|%>|%:)
    |(?P<punct>\+\+|--|::|->|&&|\|\||<=>|<<=?|[-+*/%&|^<>=!]=|[-+*/%&|^<>=!~?:;,.()\[\]{}\#])
    """,
    re.VERBOSE | re.DOTALL,
)
STOP = re.compile(r'//|/\*|"|\\?\n')  # what matters inside a preprocessor line
STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"', re.DOTALL)
SPACED = re.compile(r"\\[ \t]+\Z")
DEAD = re.compile(
    r"""(?P<block>/\*)|//[^\n]*|"(?:[^"\\\n]|\\[^\n])*+"?|^[ \t]*\#[ \t]*(?P<word>if|else|elif|endif)""",
    re.VERBOSE | re.MULTILINE,
)
GUARD = re.compile(r"#\s*(ifdef\s+__cplusplus|if\s+defined\s*\(?\s*__cplusplus\s*\)?)")
INCLUDE = re.compile(r'[ \t]*#[ \t]*include[ \t]*(?:"([^"\n]+)"|<([^>\n]+)>)')

PAIRS = {"(": ")", "[": "]", "{": "}"}
ATTRIBUTES = {
    "__attribute__", "__attribute", "__declspec", "alignas", "_Alignas", "__align__", "decltype",
    "typeof", "__typeof__", "explicit", "noexcept", "throw", "__launch_bounds__", "_Pragma",
}  # fmt: skip
SPECIFIERS = {
    "static", "inline", "extern", "constexpr", "consteval", "constinit", "explicit", "virtual",
    "friend", "typedef", "const", "volatile", "register", "thread_local", "mutable", "export",
    "__inline", "__inline__", "__forceinline", "__forceinline__", "__noinline__", "__global__",
    "__device__", "__host__", "__constant__", "__shared__", "__managed__", "__extension__",
}  # fmt: skip
TYPES = {
    "void", "bool", "char", "short", "int", "long", "float", "double", "signed", "unsigned",
    "auto", "wchar_t", "char8_t", "char16_t", "char32_t", "class", "struct", "union", "enum",
}  # fmt: skip
OTHER = {
    "if", "else", "for", "while", "do", "switch", "case", "default", "return", "goto", "break",
    "continue", "try", "catch", "new", "delete", "sizeof", "using", "namespace", "template",
    "requires", "concept", "static_assert", "_Static_assert", "asm", "__asm", "__asm__",
    "co_return", "co_await", "co_yield", "alignof", "typeid", "this",
}  # fmt: skip
NOT_NAMES = SPECIFIERS | TYPES | OTHER
CONSTANT = re.compile(r"[A-Z][A-Z0-9_]{2,}")
UNSEEN = ("directive", "condition")


class Unclear(Exception):
    """The structure of this file cannot be read with certainty."""


def handles(path):
    return PurePosixPath(path).suffix.lower() in SUFFIXES


@lru_cache(maxsize=64)
def read(text):
    """Every definition in file order, or None if the structure is not clear."""
    text = plain(text)
    try:
        return tuple(Scan(text).definitions())
    except Unclear:
        return None


def plain(text):
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def choices(text):
    """(label, definition) for everything that can be told apart, and the labels of what
    cannot, because the name and the parameters occur twice. None if unclear."""
    known = read(text)
    if known is None:
        return None
    names, fulls = Counter(d.name for d in known), Counter(d.full for d in known)
    clear = [(d.name if names[d.name] == 1 else d.full, d) for d in known if fulls[d.full] == 1]
    return clear, [full for full, times in fulls.items() if times > 1]


def find(text, wanted):
    """The definitions that a label can mean, or None if unclear."""
    known = read(text)
    if known is None:
        return None
    return [d for d in known if d.full == wanted] or [d for d in known if d.name == wanted]


def changed(before, after):
    """Labels of the definitions that differ, ignoring comments and layout, and which of
    them are kernels. None if either text is unclear."""
    old, new = read(before), read(after)
    if old is None or new is None:
        return None
    sides = []
    for side in (old, new):
        texts = {}
        for found in side:
            texts.setdefault(found.full, []).append(found.digest)
        sides.append((texts, Counter(d.name for d in side)))
    (left, few), (right, many) = sides
    names, kernels = set(), set()
    for found in (*old, *new):
        if left.get(found.full) != right.get(found.full):
            single = few[found.name] <= 1 and many[found.name] <= 1
            names.add(shown := found.name if single else found.full)
            if found.kind == "kernel":
                kernels.add(shown)
    return sorted(names), sorted(kernels)


def words(text):
    """Every identifier outside comments, strings and preprocessor lines. None if unclear."""
    try:
        scan = Scan(plain(text), structure=False)
    except Unclear:
        return None
    return {t for t, kind in zip(scan.text, scan.kind) if kind == "word"}


def includes(text):
    """(name, quoted) of each #include. Falls back to the plain lines of an unclear file."""
    text = plain(text)
    try:
        scan = Scan(text, structure=False)
        lines = [t for t, kind in zip(scan.text, scan.kind) if kind == "directive"]
    except Unclear:
        lines = text.split("\n")
    found = [INCLUDE.match(line) for line in lines]
    return list(dict.fromkeys((m[1] or m[2], m[1] is not None) for m in found if m))


class Scan:
    def __init__(self, text, structure=True):
        self.source = text
        self.text, self.kind, self.at = [], [], []  # one entry per token
        self.linkage = 0  # `extern "C" {` seen only by C++
        self.tokens()
        if structure:
            self.pair()

    # Tokens

    def tokens(self):
        source, pos, fresh = self.source, 0, True
        while pos < len(source):
            found = TOKEN.match(source, pos)
            if not found:
                raise Unclear  # an open string, a stray character
            kind, end = found.lastgroup, found.end()
            if found["raw"]:
                kind, close = "string", ")" + found["mark"] + '"'
                end = self.after(close, end)
            if kind == "space":
                fresh = fresh or "\n" in found[0]
            elif kind == "line":
                self.unspaced(found[0])
            elif kind == "block":
                end = self.after("*/", end)
            elif found[0] == "#":
                if not fresh:
                    raise Unclear
                end = self.directive(pos)
            elif kind == "digraph":
                raise Unclear
            elif kind != "joined":
                self.add(source[pos:end], kind, pos)
                fresh = False
            pos = end
        if self.linkage:
            raise Unclear

    def add(self, text, kind, pos):
        self.text.append(text)
        self.kind.append(kind)
        self.at.append(pos)

    def after(self, close, pos):
        end = self.source.find(close, pos)
        if end < 0:
            raise Unclear
        return end + len(close)

    def unspaced(self, line):
        """Compilers disagree about a backslash followed by spaces at the end of a line."""
        if line[-1] in " \t" and SPACED.search(line[line.rfind("\\") :] if "\\" in line else ""):
            raise Unclear

    def directive(self, start):
        """Store one preprocessor line without its comments. Returns its end."""
        source, pos, parts = self.source, start, []
        while True:
            stop = STOP.search(source, pos)
            parts.append(source[pos : stop.start() if stop else len(source)])
            if not stop:
                end = len(source)
                break
            mark, pos = stop[0], stop.end()
            if mark == "\n":
                self.unspaced(parts[-1] or " ")
                end = stop.start()
                break
            if mark == "//":
                comment = TOKEN.match(source, stop.start())
                self.unspaced(comment[0])
                end = comment.end()
                break
            if mark == "/*":
                pos = self.after("*/", pos)
            elif mark == '"':
                if source[stop.start() - 1] == "R":
                    raise Unclear  # a raw string inside a macro
                found = STRING.match(source, stop.start())
                if not found:
                    raise Unclear
                parts.append(found[0])
                pos = found.end()
            parts.append(" ")
        text = " ".join("".join(parts).split())
        word = re.match(r"#\s*(\w*)", text)[1]
        if word == "define":
            self.balanced(parts)
        if word.startswith(("if", "el")) or word == "endif":
            self.add(text, "condition", start)
            if re.fullmatch(r"#\s*if\s+0", text):
                end = self.dead(end)
            if word == "endif":
                self.drop_linkage()
        else:
            self.add(text, "directive", start)
        return end

    def balanced(self, parts):
        """A macro that opens or closes a bracket would hide it from this scanner."""
        body = "".join(part for part in parts if not part.startswith('"'))
        depth = 0
        for mark in re.findall(r"[(){}\[\]]", re.sub(r"'(?:[^'\\]|\\.)'", "", body)):
            depth += 1 if mark in PAIRS else -1
            if depth < 0:
                raise Unclear
        if depth:
            raise Unclear

    def dead(self, pos):
        """Skip the text after `#if 0`, up to its #else, #elif or #endif."""
        depth = 0
        while found := DEAD.search(self.source, pos):
            pos = found.end()
            if found["block"]:
                pos = self.after("*/", pos)
            elif found["word"] == "if":
                depth += 1
            elif found["word"] and not depth:
                return found.start()
            elif found["word"] == "endif":
                depth -= 1
        raise Unclear

    def drop_linkage(self):
        """Forget `extern "C" {` and its `}` where only C++ sees them. They hold no name."""
        for size, inside in ((5, ["extern", '"C"', "{"]), (3, ["}"])):
            if self.text[1 - size : -1] == inside and len(self.text) >= size and GUARD.fullmatch(self.text[-size]):
                del self.text[-size:], self.kind[-size:], self.at[-size:]
                self.linkage += 1 if size == 5 else -1
                if self.linkage < 0:
                    raise Unclear
                return

    # Structure

    def pair(self):
        """Match all brackets. Every branch of a condition has to be balanced by itself."""
        self.match, self.conditions = {}, []  # conditions: how many came before each token
        opened, floors, seen = [], [0], 0
        for i, (text, kind) in enumerate(zip(self.text, self.kind)):
            self.conditions.append(seen)
            if kind == "condition":
                seen += 1
                if re.match(r"#\s*if", text):
                    floors.append(len(opened))
                elif len(floors) == 1 or len(opened) != floors[-1]:
                    raise Unclear
                elif re.match(r"#\s*endif", text):
                    floors.pop()
            elif kind == "punct" and text in PAIRS:
                opened.append(i)
            elif kind == "punct" and text in ")]}":
                if len(opened) <= floors[-1] or PAIRS[self.text[opened[-1]]] != text:
                    raise Unclear
                self.match[opened.pop()] = i
        if opened or len(floors) > 1:
            raise Unclear

    def definitions(self):
        self.breaks = [m.start() for m in re.finditer("\n", self.source)]
        self.found = []
        self.scopes = [("file", "", None)]  # kind, prefix of names, class name
        self.items, self.split = [], False  # tokens since the last declaration
        i = 0
        while i < len(self.text):
            text, kind = self.text[i], self.kind[i]
            if kind == "condition":
                self.split = self.split or bool(self.items)
            elif kind == "directive":
                pass
            elif text in ("(", "["):
                self.items.append(i)
                end = self.match[i]
                self.split = self.split or self.conditions[i] != self.conditions[end]
                i = end
            elif text == "{":
                i = self.brace(i)
                continue
            elif text == "}":
                scope = self.scopes.pop()
                self.reset(i if scope[0] == "class" else None)
            elif text == ";":
                self.reset()
            elif text == ":" and self.items and self.word(-1) in ("public", "private", "protected"):
                self.reset()
            else:
                self.items.append(i)
            i += 1
        return self.found

    def reset(self, closed=None):
        """After a type, more declarators can follow its closing brace."""
        self.items, self.split = [] if closed is None else [closed], False

    def word(self, index):
        return self.text[self.items[index]]

    def texts(self, items):
        return [self.text[i] for i in items]

    def brace(self, i):
        """Decide what a brace between declarations opens. Returns where to go on."""
        if self.split or not self.items:
            raise Unclear
        items = self.without_templates(self.items)
        texts = self.texts(items)
        linkage = False
        while texts and (texts[0] == "export" or texts[0] == "extern" and texts[1:2] and texts[1][0] == '"'):
            size = 1 if texts[0] == "export" else 2
            linkage = size == 2
            items, texts = items[size:], texts[size:]
        prefix = self.scopes[-1][1]
        if not items and linkage:
            return self.enter("linkage", prefix, None, i)
        if not items or {"requires", "asm", "__asm", "__asm__"} & set(texts):
            raise Unclear
        if texts[0] == "namespace" or texts[:2] == ["inline", "namespace"]:
            names = [t for n, t in zip(items, texts) if not self.is_attribute(n)]
            names = [t for t in names if t not in ("inline", "namespace")]
            if any(t != "::" and self.kind_of(t) != "word" for t in names):
                raise Unclear
            if any(a != "::" and b != "::" for a, b in zip(names, names[1:])):
                raise Unclear  # a macro beside the name
            return self.enter("namespace", prefix + "".join(names) + ("::" if names else ""), None, i)
        if "operator" not in texts:
            if "=" in texts:
                value = texts[texts.index("=") + 1 :]
                if {"template", "namespace"} & set(texts) or (
                    "[" not in value and ";" in self.text[i : self.match[i]]
                ):  # only a lambda holds statements
                    raise Unclear
                return self.initializer(i, True)
            if head := self.type_head(items, texts):
                kind, name = head
                if kind == "enum":
                    self.reset(self.match[i])
                    return self.match[i] + 1
                if kind == "value":
                    return self.initializer(i, False)
                return self.enter("class", prefix + (name + "::" if name else ""), name, i)
            if "(" not in texts:
                if len(items) < 2 or not (texts[-1] == "[" or self.kind[items[-1]] == "word"):
                    raise Unclear
                return self.initializer(i, False)
        return self.function(items, texts, i)

    def enter(self, kind, prefix, name, i):
        self.scopes.append((kind, prefix, name))
        self.reset()
        return i + 1

    @staticmethod
    def kind_of(text):
        return "word" if text[0].isalpha() or text[0] in "_$" else "other"

    def is_attribute(self, i):
        """Whether this bracket opens [[…]]."""
        return self.text[i] == "[" and self.text[i + 1] == "["

    def without_templates(self, items):
        while items and self.text[items[0]] == "template":
            texts, depth = self.texts(items), 0
            for n, text in enumerate(texts[1:], 1):
                depth += (text == "<") - (text == ">")
                if depth <= 0:
                    break
            if len(texts) < 3 or depth or n == 1:
                raise Unclear
            items = items[n + 1 :]
        return items

    def initializer(self, i, assigned):
        """Skip a value in braces, up to the end of its declaration."""
        first, i = i, i
        while i < len(self.text):
            text = self.text[i]
            if text in PAIRS and self.kind[i] == "punct":
                end = self.match[i]
                after = end + 1
                while after < len(self.text) and self.kind[after] in UNSEEN:
                    after += 1
                follows = self.text[after] if after < len(self.text) else ""
                if text == "{" and (not follows or self.kind[after] in ("word", "string")):
                    raise Unclear
                if i == first and not assigned and (follows not in (";", ",") or ";" in self.text[i:end]):
                    raise Unclear
                i = end
            elif text == ";":
                return i
            elif text == "}":
                raise Unclear
            i += 1
        raise Unclear

    def type_head(self, items, texts):
        """("class", name), ("enum", None), ("value", None), or None if this is no type."""
        n = 0
        while n < len(texts) and (texts[n] in SPECIFIERS or texts[n] in ATTRIBUTES or
                                  self.is_attribute(items[n]) or texts[n] == "(" and n and texts[n - 1] in ATTRIBUTES):  # fmt: skip
            n += 1
        if texts[n : n + 1] not in (["class"], ["struct"], ["union"], ["enum"]):
            return None
        keyword, name, depth = texts[n], [], 0
        for k in range(n + 1, len(texts)):
            text, last = texts[k], texts[k - 1]
            if text == ":" and not depth:
                break
            if text == "(" and not depth:
                if last not in ATTRIBUTES:
                    return None  # a function that returns the type
            elif text == "[" and not depth:
                if not self.is_attribute(items[k]):
                    return "value", None
            elif text in ("<", ">") or depth or text == "::":
                depth += (text == "<") - (text == ">")
                name.append(items[k])
            elif self.kind[items[k]] != "word":
                if text in ("*", "&"):
                    return "value", None
                raise Unclear
            elif text not in ATTRIBUTES and not (text == "final" and name):
                name = name + [items[k]] if last == "::" else [items[k]]
        if depth:
            raise Unclear
        if keyword == "enum":
            return "enum", None
        return "class", self.join(name[0], self.last(name[-1])) if name else ""

    def last(self, i):
        return self.match.get(i, i)

    def join(self, start, end):
        """The code from one token to another, in one layout whatever the source has."""
        result = ""
        for i in range(start, end + 1):
            text = self.text[i]
            if self.kind[i] in UNSEEN:
                continue
            before = result[-1:]
            if before == "," or (before.isalnum() or before in ("_", "$")) and before and (
                self.kind[i] in ("word", "number", "string", "char") or text in ("*", "&", "&&")
            ):
                result += " "
            elif before in (">", "*", "&") and before and self.kind[i] == "word" and (
                before == ">" or text in ("const", "volatile", "__restrict__", "__restrict", "restrict")
            ):
                result += " "
            result += text
        return result

    # Functions

    def function(self, items, texts, i):
        name, params = self.locate(items, texts)
        first = self.path(items, texts, name)
        typed = self.check_before(items[:first], texts[:first])
        if name + 1 == params and texts[name] in NOT_NAMES:
            raise Unclear
        path = self.join(items[first], self.last(items[params - 1]))
        constructor = "operator" not in texts[first:params] and self.is_constructor(texts[first:params])
        tail, listed = self.check_after(items, texts, params, typed and not constructor)
        body = self.body(i) if listed else i
        parameters = self.join(items[params], self.match[items[params]])
        prefix = self.scopes[-1][1]
        if "friend" in texts[:first]:
            prefix = next(s[1] for s in reversed(self.scopes) if s[0] != "class")
        kind = "kernel" if "__global__" in texts[:first] else "function"
        if typed or constructor or "operator" in texts[first:params]:
            name, full = prefix + path, prefix + path + parameters + tail
        elif first == 0 and params + 1 == len(items) and kind == "function":
            name = full = path + parameters  # a macro, named by its literal text
            kind = "block"
        else:
            raise Unclear
        end = self.match[body]
        code = "\0".join(self.text[self.items[0] : end + 1])
        self.found.append(
            Definition(
                name, full, kind, self.line(self.items[0]), self.line(end),
                hashlib.sha256(code.encode("utf-8", "replace")).hexdigest(),
            )
        )  # fmt: skip
        self.reset()
        return end + 1

    def line(self, i):
        return bisect_right(self.breaks, self.at[i] - 1) + 1

    def is_constructor(self, texts):
        """Whether a path such as A<T>::A or A::~A repeats the name of its class."""
        flat, depth = [], 0
        for text in texts:
            depth -= text == ">"
            if not depth and text != ">":
                flat.append(text)
            depth += text == "<"
        flat = [text for text in flat if text not in ("<", "~")]
        if len(flat) > 1:
            return flat[-3:-1] == [flat[-1], "::"]
        scope, _, name = self.scopes[-1]
        return scope == "class" and bool(name) and flat == [re.sub(r"<.*", "", name).split("::")[-1]]

    def locate(self, items, texts):
        """The position of the name (or `operator`) and of the parameter list."""
        depth = 0
        for n, text in enumerate(texts):
            last = texts[n - 1] if n else ""
            if text == "operator" and not depth:
                q = n + 1
                if texts[q : q + 2] == ["(", "("] and self.match[items[q]] == items[q] + 1:
                    return n, q + 1
                while q < len(texts) and texts[q] != "(":
                    q += 1
                if q == len(texts) or q == n + 1:
                    raise Unclear
                return n, q
            if text in ("<", ">"):
                depth += 1 if text == "<" else -1
                if depth < 0:
                    raise Unclear
            elif depth:
                continue
            elif text == "(":
                if last in ATTRIBUTES:
                    continue
                if last == ">":
                    return self.angle(texts, n - 1) - 1, n
                if not n or self.kind[items[n - 1]] != "word" or last in NOT_NAMES:
                    raise Unclear
                return n - 1, n
            elif text in (",", ":", "="):
                raise Unclear
        raise Unclear

    def angle(self, texts, n):
        """The `<` that belongs to the `>` at n, with a word before it."""
        depth = 0
        while n > 0:
            depth += (texts[n] == ">") - (texts[n] == "<")
            if not depth:
                return n
            n -= 1
        raise Unclear

    def path(self, items, texts, n):
        """Where the qualified name starts that ends at n."""
        if self.kind[items[n]] != "word":
            raise Unclear
        if n and texts[n - 1] == "~":
            n -= 1
        while n and texts[n - 1] == "::":
            n -= 1
            if n and texts[n - 1] == ">":
                n = self.angle(texts, n - 1)
                if not n or self.kind[items[n - 1]] != "word" or texts[n - 1] in NOT_NAMES:
                    raise Unclear
                n -= 1
            elif n and self.kind[items[n - 1]] == "word" and texts[n - 1] not in NOT_NAMES:
                n -= 1
            else:
                break
        return n

    def check_before(self, items, texts):
        """Whether a return type is there. Anything unknown is refused."""
        depth, typed = 0, False
        for n, text in enumerate(texts):
            if text in ("<", ">"):
                depth += 1 if text == "<" else -1
                if depth < 0:
                    raise Unclear
            elif depth:
                continue
            elif text == "(":
                if not n or texts[n - 1] not in ATTRIBUTES:
                    raise Unclear
                typed = typed or texts[n - 1] in ("decltype", "typeof", "__typeof__")
            elif text == "[":
                if not self.is_attribute(items[n]):
                    raise Unclear
            elif self.kind[items[n]] == "word":
                if text in OTHER:
                    raise Unclear
                typed = typed or text not in SPECIFIERS and text not in ATTRIBUTES
            elif text not in ("::", "*", "&", "&&"):
                raise Unclear
        if depth:
            raise Unclear
        return typed

    def check_after(self, items, texts, params, typed):
        """What follows the parameters: the part that tells overloads apart, and whether
        a constructor lists its members."""
        tail = ""
        for n in range(params + 1, len(texts)):
            text, last = texts[n], texts[n - 1]
            if text == "->":
                return tail, False
            if text == ":":
                if typed:
                    raise Unclear
                return tail, True
            if text in ("const", "volatile", "&", "&&"):
                tail += " " + text
            elif text == "(" and last in ATTRIBUTES or text == "[" and self.is_attribute(items[n]):
                continue
            elif text in ATTRIBUTES or text in ("override", "final", "mutable"):
                continue
            elif not (typed and CONSTANT.fullmatch(text)):
                raise Unclear
        return tail, False

    def body(self, i):
        """The brace of the body, after members that are initialized in braces."""
        while True:
            if self.text[i] == "{" and self.text[i - 1] in (")", "}", "."):
                return i
            if self.text[i] in PAIRS:
                i = self.match[i]
            elif self.text[i] in (";", "}") or self.kind[i] in UNSEEN:
                raise Unclear
            i += 1
            if i >= len(self.text):
                raise Unclear
