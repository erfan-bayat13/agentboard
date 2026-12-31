"""Finding functions and kernels in C, C++ and CUDA. All sources are invented."""

import random
import time
import unittest

from agentboard import cfamily
from agentboard.repository import MAX_TEXT, changes

# A wrapper around two kernels, as in a small CUDA project.
CUDA = r"""#include <cuda_runtime.h>
#define BLOCK 256
#define CHECK(call) do { if ((call) != 0) { fail(#call); } } while (0)

/* A comment with void fake() { and an apostrophe: don't */
static const char *HELP = "void quoted() { \" }";
static const char *RAW = R"doc( void raw() { " )doc";

template <typename T, int N = 3>
__global__ void __launch_bounds__(BLOCK)
blur(T *out, const T *in,
     int n)
{
  // } this brace is a comment
  int i = threadIdx.x + '}' - '\'';
#pragma unroll
  for (int k = 0; k < N; ++k) { out[i] += in[i] / 3.0f; }
}

__global__ void scale(float *a, float by) { a[threadIdx.x] *= by; }

__host__ __device__ inline float mix(float a, float b) { return a + b; }
__host__ __device__ inline double mix(double a, double b) { return a + b; }

extern "C" int run_blur(float *out, const float *in, int n) {
  CHECK(cudaMalloc(&out, n));
  blur<float><<<1, BLOCK>>>(out, in, n);
  return 1'000;
}
"""

CLASSES = r"""#pragma once
#ifdef __cplusplus
extern "C" {
#endif
int plain(void);
#ifdef __cplusplus
}
#endif
namespace lab { namespace detail {
struct Point { float x, y; } origin = {0, 0};
enum class Mode : int { fast, slow };
template <class T, class = std::enable_if_t<(sizeof(T) > 4)>>
class EXPORT Runner final : public Base<T>, private Other {
 public:
  explicit Runner(int n) : Base<T>(n), size_{n}, list{1, 2} { start(); }
  ~Runner() noexcept(true) { stop(); }
  T operator()(int i) const { return i; }
  Runner &operator=(const Runner &other) = default;
  operator bool() const { return size_ > 0; }
  friend bool operator==(const Runner &a, const Runner &b) { return true; }
  T at(int i) { return i; }
  T at(int i) const { return i; }
  void later(int i);
 private:
  int size_{0};
  std::vector<int> list = {1, 2, 3};
};
template <class T, class U>
void Runner<T, U>::later(int i) { auto f = [=](int x) { return x + i; }; f(1); }
}  // namespace detail
Outer::Outer(float x) : value(x) {}
auto last() -> std::pair<int, int> { return {1, 2}; }
std::function<void(int)> make(int a) { return {}; }
}
TEST(Runner, Starts) { EXPECT_TRUE(true); }
"""


def names(text):
    known = cfamily.read(text)
    return known and [(d.full, d.kind) for d in known]


def block(text, found):
    return "\n".join(text.splitlines()[found.start - 1 : found.end])


class ReadTest(unittest.TestCase):
    def test_kernels_and_wrappers(self):
        self.assertEqual(
            names(CUDA),
            [
                ("blur(T *out, const T *in, int n)", "kernel"),
                ("scale(float *a, float by)", "kernel"),
                ("mix(float a, float b)", "function"),
                ("mix(double a, double b)", "function"),
                ("run_blur(float *out, const float *in, int n)", "function"),
            ],
        )
        blur, scale, *_, run = cfamily.read(CUDA)
        self.assertTrue(block(CUDA, blur).startswith("template <typename T, int N = 3>\n__global__"))
        self.assertTrue(block(CUDA, blur).endswith("/ 3.0f; }\n}"))
        self.assertEqual(scale.start, scale.end)
        self.assertTrue(block(CUDA, run).endswith("return 1'000;\n}"))

    def test_classes_and_namespaces(self):
        inside = "lab::detail::Runner::"
        self.assertEqual(
            [name for name, _ in names(CLASSES)],
            [
                inside + "Runner(int n)", inside + "~Runner()", inside + "operator()(int i) const",
                inside + "operator bool() const",
                "lab::detail::operator==(const Runner &a, const Runner &b)",
                inside + "at(int i)", inside + "at(int i) const",
                "lab::detail::Runner<T, U>::later(int i)",
                "lab::Outer::Outer(float x)", "lab::last()", "lab::make(int a)",
                "TEST(Runner, Starts)",
            ],
        )  # fmt: skip
        self.assertEqual({d.kind for d in cfamily.read(CLASSES)}, {"function", "block"})

    def test_line_endings_and_marks_do_not_shift_lines(self):
        for text in (CUDA, CLASSES):
            expected = cfamily.read(text)
            for other in ("\ufeff" + text, text.replace("\n", "\r\n"), text.replace("\n", "\r")):
                self.assertEqual(cfamily.read(other), expected)

    def test_what_is_not_a_definition(self):
        for text in (
            "", "\n\n", "// void f() {}\n", "/* void f() {} */", "#define F(x) void x() { }\n",
            "int f(int a);", "int a[] = {1, 2};", "struct A { int x; };", "enum { ONE, TWO };",
            "typedef struct { int x; } Point;", "#if 0\nvoid f() { it's } \" {\n#endif\n",
            "auto f = [](int a) { return a; };", "using A = B;", 'static_assert(1 < 2, "x");',
            "#define LONG(x) \\\n  do { x; } \\\n  while (0)\n", "struct tag value = {1, {2}}, other;",
            "class A;", "A() = delete;",
        ):  # fmt: skip
            with self.subTest(text):
                self.assertEqual(cfamily.read(text), ())

    def test_what_cannot_be_read(self):
        for reason, text in {
            "a brace is missing": "void f() {",
            "a brace too many": "void f() {}}",
            "crossed brackets": "void f(int a[)]) {}",
            "an open comment": "void f() {} /* ",
            "an open string": 'void f() { "a\n; }',
            "an open raw string": 'void f() { R"x( )"; }',
            "a condition splits a body": "#ifdef A\nvoid f() {\n#else\nvoid f(int a) {\n#endif\n}\n",
            "a condition inside a body splits a block": "void f() {\n#ifdef A\nif (a) {\n#else\n{\n#endif\n}\n}",
            "a condition splits a signature": "#ifdef A\n__global__\n#endif\nvoid f(int a) {}",
            "a condition splits the parameters": "void f(int a\n#ifdef A\n, int b\n#endif\n) {}",
            "two signatures, one body": "#ifdef A\nvoid f(int a)\n#else\nvoid f(float a)\n#endif\n{}",
            "an open condition": "#ifdef A\nvoid f() {}\n",
            "a macro hides a brace": "#define BEGIN {\nvoid f() BEGIN }",
            "a macro closes and opens": "#define NEXT } void g() {\nvoid f() { NEXT }",
            "a macro makes the signature": "KERNEL(blur)(float *a) {}",
            "a macro statement before a function": "DECLARE(x)\nint f(int a) {}",
            "a macro before a block": "NAMESPACE lab {\nvoid f() {}\n}",
            "a function that returns a function": "void (*pick(int a))(float) { return 0; }",
            "a macro before a template": "BEGIN_LIB\ntemplate <class T = int>\nclass A {\n  void f() {}\n};",
            "statements in a value": "int a = b { void f() {} ; };",
            "a constraint": "template <class T> requires C<T> void f(T a) {}",
            "a function try block": "A::A() try : x(1) {} catch (...) {}",
            "old parameters": "int f(a) int a; { return a; }",
            "statements outside a function": "if (a) { b(); }",
            "inline assembly": "__asm { mov eax, 1 }",
            "digraphs": "void f() <% %>",
            "a stray character": "void f() { ` }",
            "spaces after a continuation": "// a \\  \nvoid f() {}\n",
            "Python": "def train():\n    return {'a': 1}\n",
        }.items():
            with self.subTest(reason):
                self.assertIsNone(cfamily.read(text))
                self.assertIsNone(cfamily.choices(text))
                self.assertIsNone(cfamily.changed("", text))

    def test_conditions_that_do_not_split_anything(self):
        text = "#ifdef A\nvoid f() {\n#if B\n  g();\n#else\n  h();\n#endif\n}\n#else\nvoid f() {}\n#endif\nvoid g() {}\n"
        self.assertEqual([d.full for d in cfamily.read(text)], ["f()", "f()", "g()"])
        clear, twice = cfamily.choices(text)
        self.assertEqual(([name for name, _ in clear], twice), (["g"], ["f()"]))
        self.assertEqual(len(cfamily.find(text, "f")), 2)

    def test_overloads(self):
        clear, twice = cfamily.choices(CUDA)
        self.assertEqual(
            [name for name, _ in clear],
            ["blur", "scale", "mix(float a, float b)", "mix(double a, double b)", "run_blur"],
        )
        self.assertEqual(twice, [])
        self.assertEqual(len(cfamily.find(CUDA, "mix")), 2)
        self.assertEqual([d.start for d in cfamily.find(CUDA, "mix(double a, double b)")], [23])
        self.assertEqual(cfamily.find(CUDA, "mix(int a, int b)"), [])


class ChangedTest(unittest.TestCase):
    def test_changes(self):
        for old, new, expected in (
            ("/ 3.0f", "/ 2.0f", (["blur"], ["blur"])),
            ("return a + b; }\n\n", "return b + a; }\n\n", (["mix(double a, double b)"], [])),
            ("a[threadIdx.x] *= by;", "a[ threadIdx.x ]\n *=by; // same\n", ([], [])),
            ("#pragma unroll", "#pragma unroll 2", (["blur"], ["blur"])),
            ("scale(float *a, float by)", "scale(float *a, float by, int n)", (["scale"], ["scale"])),
            ("__global__ void scale", "void scale", (["scale"], ["scale"])),
            ("CHECK(cudaMalloc(&out, n));", "", (["run_blur"], [])),
            ('" }"', '" }}"', ([], [])),
            ("#define BLOCK 256", "#define BLOCK 512", ([], [])),
        ):
            with self.subTest(new):
                self.assertEqual(CUDA.count(old), 1)
                self.assertEqual(cfamily.changed(CUDA, CUDA.replace(old, new)), expected)
        self.assertEqual(cfamily.changed("", "void f() {}\nvoid f(int a) {}"), (["f()", "f(int a)"], []))
        self.assertEqual(cfamily.changed("void f() {}", "void f() {}\nvoid f(int a) {}"), (["f(int a)"], []))
        self.assertEqual(cfamily.changed("void f() { a - -b; }", "void f() { a--b; }"), (["f"], []))

    def test_files_of_a_run(self):
        def entry(text):
            return dict(hash=text, mode=33188, text=text)

        before = {"a.cu": entry(CUDA), "b.c": entry("int f() { return 1; }"), "c.rs": entry("fn f() {}")}
        after = {"a.cu": entry(CUDA.replace("/ 3.0f", "/ 2.0f")), "b.c": entry("int f() {"), "c.rs": entry("fn g() {}"),
                 "d.HPP": entry("int f() { return 1; }")}  # fmt: skip
        files = {f["path"]: (f["functions"], f["kernels"]) for f in changes(before, after, [])[0]}
        self.assertEqual(files, {"a.cu": (["blur"], ["blur"]), "b.c": (None, []), "c.rs": (None, []), "d.HPP": (["f"], [])})
        # A file without readable text says nothing about its functions.
        [file] = changes({"a.cu": dict(hash="1", mode=1)}, {"a.cu": entry(CUDA)}, [])[0]
        self.assertIsNone(file["functions"])


class RobustTest(unittest.TestCase):
    def test_invented_files_are_read_exactly(self):
        """Random declarations around known functions. Each is found, with its lines."""
        fillers = (
            "int a{n} = {{1, 2}};", "struct S{n} {{ int x; }};", "// }} void no() {{", "/* {{ */",
            "#if defined(A) && 1\nint b{n};\n#endif", '#define M{n} "}}"', "enum {{ E{n} = '}}' }};",
            "typedef void (*fn{n})(int);", "", "extern int c{n};", "int d{n}{{3}};",
        )  # fmt: skip
        heads = (
            ("__global__ void {}(float *a)", "kernel"), ("static inline int {}()", "function"),
            ("template <int N = (3 > 2)>\nvoid\n{}(int (&a)[N])", "function"),
            ("std::map<int, std::vector<int>> {}(int a = 3)", "function"),
            ("__attribute__((noinline)) const char *{}(...)", "function"),
        )  # fmt: skip
        bodies = ("{ }", "{\n  if (a < b) { c(); }\n}", '{ s = "}"; // }\n}', "{\n#if X\n  { }\n#endif\n}")
        rng = random.Random(14)
        for _ in range(200):
            text, expected = "", []
            for n in range(rng.randrange(12)):
                text += rng.choice(fillers).format(n=n) + "\n"
                head, kind = rng.choice(heads)
                code = head.format(f"f{n}") + rng.choice((" ", "\n")) + rng.choice(bodies)
                start = text.count("\n") + 1
                expected.append((f"f{n}", kind, start, start + code.count("\n")))
                text += code + "\n"
            found = [(d.name, d.kind, d.start, d.end) for d in cfamily.read(text)]
            self.assertEqual(found, expected, text)

    def test_damaged_files_never_raise(self):
        rng = random.Random(41)
        pieces = ["{", "}", "(", ")", "<", ">", '"', "'", "/*", "*/", "//", "#if 0\n", "#endif\n", "#else\n", "\\\n",
                  "::", "~", "operator", "template", "=", ";", ":", ",", "[", "]", 'R"(', "\0", "é", "class ", "->", "\\"]  # fmt: skip
        read = 0
        for turn in range(1500):
            text = rng.choice((CUDA, CLASSES))
            for _ in range(rng.randrange(1, 5)):
                at = rng.randrange(len(text))
                end = at + rng.choice((0, 0, 1, 3, 40))
                text = text[:at] + rng.choice(["", *pieces]) + text[end:]
            for found in cfamily.read(text) or ():
                self.assertTrue(1 <= found.start <= found.end <= text.count("\n") + 1)
                self.assertTrue(found.name and found.full)
                read += 1
            cfamily.words(text), cfamily.includes(text)
        self.assertGreater(read, 500)
        for _ in range(1500):  # nothing but pieces
            cfamily.read("".join(rng.choices([*pieces, "a", " ", "void ", "f", "1"], k=rng.randrange(40))))

    def test_large_input_takes_linear_time(self):
        def fill(piece):
            return piece * (MAX_TEXT // len(piece))

        for text in (
            fill(CUDA.replace("#include", "//")), fill("{"), fill("("), fill("}"), fill("[["), fill("<"), fill("a<"),
            fill("a<b>::"), fill("::a"), fill("~"), fill("/*"), fill("//\\\n"), fill('"'), fill('\\"'), fill('"\\"'), fill("'"),
            fill("#if 0\n"), fill("#if A\n"), fill("#if 0\n#endif\n"), "#if 0\n" + fill('\\"'), "#if 0\n" + fill("/*"),
            "#define A " + fill('\\"'), "#define A " + fill("/* "), "#define A " + fill("\\ "), "// " + fill("\\ "),
            fill("template<"), fill("template<a>"), fill("operator"), fill("operator("), fill("a "), fill("a=1,"), fill("1'1"),
            "A::A():" + fill("b{1},") + "c{1}{}", "int a=" + fill("{}+") + "1;", "int a" + fill("{},") + ";",
            fill("void f(){}"), fill("class a{"), fill("namespace a{"), fill("struct A{}b,"), fill('R"('), fill("\\\n"),
            fill("#define A(x) {x}\n"), "void f(){" + fill("{}") + "}", fill("a(b)"), fill("a:"), fill("const "),
            "namespace " + fill("a::") + "b {}", "void " + fill("a::") + "b() {}", "void f()" + fill("const ") + "{}",
        ):  # fmt: skip
            with self.subTest(text[:30]):
                start = time.perf_counter()
                cfamily.read(text)
                self.assertLess(time.perf_counter() - start, 1.5)  # usually below 0.4


if __name__ == "__main__":
    unittest.main()
