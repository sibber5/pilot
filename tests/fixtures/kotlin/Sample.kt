/* class FakeClass {} fun insideBlockComment() {} */
val rawText = """
fun insideString() {}
"""

@JvmStatic
fun annotated(): Int {
    return 1
}

fun oneLiner(x: Int) = helper(x)

fun second(y: Int): Int {
    return y + 1
}

fun higherOrder(cb: (Int) -> Unit, items: List<String> = emptyList()): Int {
    return items.size
}

/**
 * Café — λ 🔍 测试
 * Control ESC: 
 */
class Foo {
    companion object {
        fun create(): Foo = Foo()
    }

    fun member(z: Int): Int {
        return second(z)
    }
}

fun helper(v: Int): Int = v
