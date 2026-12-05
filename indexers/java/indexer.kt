package indexer

import com.sun.source.tree.*
import com.sun.source.util.*
import java.io.File
import java.io.PrintStream
import java.nio.charset.StandardCharsets
import java.util.TreeSet
import javax.tools.JavaCompiler
import javax.tools.JavaFileObject
import javax.tools.SimpleJavaFileObject
import javax.tools.StandardJavaFileManager
import javax.tools.ToolProvider
import kotlin.system.exitProcess

data class SymbolRecord(
    val file: String,
    val symbol_name: String,
    val symbol_type: String,
    val line_range: IntArray,
    val signature: String,
    val docstring: String?,
    val callees: List<String>,
    val cyclomatic_complexity: Int = 1
) {
    fun toJson(): String {
        val sb = StringBuilder()
        sb.append("  {\n")
        sb.append("    \"file\": \"").append(escapeJson(file)).append("\",\n")
        sb.append("    \"symbol_name\": \"").append(escapeJson(symbol_name)).append("\",\n")
        sb.append("    \"symbol_type\": \"").append(escapeJson(symbol_type)).append("\",\n")
        sb.append("    \"line_range\": [").append(line_range[0]).append(", ").append(line_range[1]).append("],\n")
        sb.append("    \"signature\": \"").append(escapeJson(signature)).append("\",\n")
        if (docstring != null) {
            sb.append("    \"docstring\": \"").append(escapeJson(docstring)).append("\",\n")
        } else {
            sb.append("    \"docstring\": null,\n")
        }
        sb.append("    \"callees\": [")
        for (i in callees.indices) {
            sb.append("\"").append(escapeJson(callees[i])).append("\"")
            if (i < callees.size - 1) sb.append(", ")
        }
        sb.append("],\n")
        sb.append("    \"cyclomatic_complexity\": ").append(cyclomatic_complexity).append("\n")
        sb.append("  }")
        return sb.toString()
    }

    private fun escapeJson(s: String?): String {
        if (s == null) return ""
        val sb = StringBuilder(s.length + 16)
        for (ch in s) {
            when (ch) {
                '\\' -> sb.append("\\\\")
                '"' -> sb.append("\\\"")
                '\b' -> sb.append("\\b")
                '\u000C' -> sb.append("\\f")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> {
                    if (ch.code < 0x20) {
                        sb.append(String.format("\\u%04x", ch.code))
                    } else {
                        sb.append(ch)
                    }
                }
            }
        }
        return sb.toString()
    }
}

fun main(args: Array<String>) {
    var filePath: String? = null
    var dirPath: String? = null

    var i = 0
    while (i < args.size) {
        when {
            args[i] == "--file" && i + 1 < args.size -> {
                filePath = args[++i]
            }
            args[i] == "--dir" && i + 1 < args.size -> {
                dirPath = args[++i]
            }
            !args[i].startsWith("--") -> {
                val f = File(args[i])
                if (f.isDirectory) {
                    dirPath = args[i]
                } else {
                    filePath = args[i]
                }
            }
        }
        i++
    }

    val files = mutableListOf<File>()
    if (filePath != null) {
        val f = File(filePath)
        if (f.exists()) files.add(f)
    } else if (dirPath != null) {
        collectJavaFiles(File(dirPath), files)
    }

    val compiler: JavaCompiler? = ToolProvider.getSystemJavaCompiler()
    if (compiler == null) {
        System.err.println("Error: System JavaCompiler not found. Run with a JDK (not JRE).")
        exitProcess(1)
    }

    val allSymbols = mutableListOf<SymbolRecord>()

    compiler.getStandardFileManager(null, null, StandardCharsets.UTF_8).use { fileManager ->
        for (f in files) {
            try {
                allSymbols.addAll(indexJavaFile(compiler, fileManager, f))
            } catch (ex: Exception) {
                System.err.println("Warning: failed to index $f: ${ex.message}")
            }
        }
    }

    val sb = StringBuilder()
    sb.append("[\n")
    for (idx in allSymbols.indices) {
        sb.append(allSymbols[idx].toJson())
        if (idx < allSymbols.size - 1) sb.append(",\n")
        else sb.append("\n")
    }
    sb.append("]\n")

    val utf8Out = PrintStream(System.out, true, StandardCharsets.UTF_8)
    utf8Out.print(sb.toString())
    utf8Out.flush()
}

private fun collectJavaFiles(dir: File, out: MutableList<File>) {
    val entries = dir.listFiles() ?: return
    for (e in entries) {
        if (e.isDirectory) {
            val name = e.name
            if (name.startsWith(".") || name == "target" || name == "build" || name == "node_modules" || name == "bin" || name == "obj" || name == "dist" || name == "vendor" || name == "venv") {
                continue
            }
            collectJavaFiles(e, out)
        } else if (e.isFile && e.name.endsWith(".java")) {
            out.add(e)
        }
    }
}

private class InMemoryJavaFileObject(
    file: File,
    private val sourceCode: String
) : SimpleJavaFileObject(file.toURI(), JavaFileObject.Kind.SOURCE) {
    override fun getCharContent(ignoreEncodingErrors: Boolean): CharSequence = sourceCode
}

fun indexJavaFile(
    compiler: JavaCompiler,
    fileManager: StandardJavaFileManager,
    file: File
): List<SymbolRecord> {
    val sourceText = file.readText(StandardCharsets.UTF_8).removePrefix("\uFEFF")
    val fileObjects = listOf(InMemoryJavaFileObject(file, sourceText))
    val task = compiler.getTask(
        null,
        fileManager,
        null,
        listOf("-proc:none"),
        null,
        fileObjects
    ) as JavacTask
    val asts = task.parse()
    val docTrees = DocTrees.instance(task)
    val sourcePositions = Trees.instance(task).sourcePositions

    val normPath = file.path.replace('\\', '/')
    val records = mutableListOf<SymbolRecord>()

    for (cu in asts) {
        val lineMap = cu.lineMap

        val scanner = object : TreePathScanner<Void?, Void?>() {
            // Stack entries are Pair(simpleName, qualifiedName) for named types, or null for anonymous classes.
            private val classStack = ArrayDeque<Pair<String, String>?>()

            override fun visitClass(node: ClassTree, p: Void?): Void? {
                val className = node.simpleName.toString()
                if (className.isEmpty()) {
                    classStack.addLast(null)
                    try {
                        super.visitClass(node, p)
                    } finally {
                        classStack.removeLast()
                    }
                    return null
                }

                val enclosing = classStack.lastOrNull()
                val qualifiedName = if (enclosing != null) "${enclosing.second}.$className" else className
                classStack.addLast(className to qualifiedName)

                try {
                    val startPos = sourcePositions.getStartPosition(cu, node)
                    val endPos = sourcePositions.getEndPosition(cu, node)
                    val startLine = lineMap.getLineNumber(startPos).toInt()
                    val endLine = lineMap.getLineNumber(endPos).toInt()

                    val tk = node.kind
                    val kind = when {
                        tk == Tree.Kind.INTERFACE -> "interface"
                        tk == Tree.Kind.ENUM -> "enum"
                        tk.toString() == "RECORD" -> "record"
                        else -> "class"
                    }

                    var sig = "$kind $qualifiedName"
                    if (node.extendsClause != null) {
                        sig += " extends " + node.extendsClause.toString()
                    }

                    val doc = extractDoc(currentPath, docTrees)

                    records.add(
                        SymbolRecord(
                            file = normPath,
                            symbol_name = qualifiedName,
                            symbol_type = kind,
                            line_range = intArrayOf(startLine, endLine),
                            signature = sig,
                            docstring = doc,
                            callees = emptyList(),
                            cyclomatic_complexity = 1
                        )
                    )

                    super.visitClass(node, p)
                } finally {
                    classStack.removeLast()
                }
                return null
            }

            override fun visitMethod(node: MethodTree, p: Void?): Void? {
                val methodName = node.name.toString()
                if (methodName.isEmpty()) {
                    return super.visitMethod(node, p)
                }
                if (classStack.isNotEmpty() && classStack.last() == null) {
                    // Method belongs to an anonymous inner class; do not attribute it to the enclosing named class.
                    return super.visitMethod(node, p)
                }

                val enclosing = classStack.lastOrNull()
                if (enclosing == null && methodName == "<init>") {
                    return super.visitMethod(node, p)
                }

                val displayMethodName = if (methodName == "<init>") enclosing!!.first else methodName
                val fullName = if (enclosing == null) displayMethodName else "${enclosing.second}.$displayMethodName"

                val startPos = sourcePositions.getStartPosition(cu, node)
                val endPos = sourcePositions.getEndPosition(cu, node)
                val startLine = lineMap.getLineNumber(startPos).toInt()
                val endLine = lineMap.getLineNumber(endPos).toInt()

                val returnType = node.returnType?.toString() ?: ""
                val params = node.parameters.toString()
                val paramStr = if (params.length >= 2 && params.startsWith("[") && params.endsWith("]")) {
                    params.substring(1, params.length - 1)
                } else {
                    params
                }
                val sig = (if (returnType.isEmpty()) "" else "$returnType ") + "$fullName($paramStr)"

                val bodyResult = scanMethodBody(node.body)

                records.add(
                    SymbolRecord(
                        file = normPath,
                        symbol_name = fullName,
                        symbol_type = if (methodName == "<init>") "constructor" else "method",
                        line_range = intArrayOf(startLine, endLine),
                        signature = sig,
                        docstring = extractDoc(currentPath, docTrees),
                        callees = bodyResult.callees,
                        cyclomatic_complexity = bodyResult.complexity
                    )
                )

                return super.visitMethod(node, p)
            }
        }
        scanner.scan(TreePath(cu), null)
    }

    return records
}

private fun extractDoc(path: TreePath?, docTrees: DocTrees): String? {
    if (path == null) return null
    return try {
        val raw = docTrees.getDocComment(path)?.trim()
        if (!raw.isNullOrEmpty()) return raw
        val doc = docTrees.getDocCommentTree(path)
        val text = doc?.toString()?.trim()
        if (text.isNullOrEmpty()) null else text
    } catch (_: Exception) {
        null
    }
}

private class BodyScanResult(
    val callees: MutableList<String> = mutableListOf(),
    var complexity: Int = 1
)

private fun scanMethodBody(body: BlockTree?): BodyScanResult {
    val res = BodyScanResult()
    if (body == null) return res

    val callSet = TreeSet<String>()
    body.accept(object : TreeScanner<Void?, Void?>() {
        override fun visitIf(node: IfTree, p: Void?): Void? {
            res.complexity++
            return super.visitIf(node, p)
        }

        override fun visitWhileLoop(node: WhileLoopTree, p: Void?): Void? {
            res.complexity++
            return super.visitWhileLoop(node, p)
        }

        override fun visitForLoop(node: ForLoopTree, p: Void?): Void? {
            res.complexity++
            return super.visitForLoop(node, p)
        }

        override fun visitEnhancedForLoop(node: EnhancedForLoopTree, p: Void?): Void? {
            res.complexity++
            return super.visitEnhancedForLoop(node, p)
        }

        override fun visitCase(node: CaseTree, p: Void?): Void? {
            if (node.expressions != null && node.expressions.isNotEmpty()) {
                res.complexity++
            }
            return super.visitCase(node, p)
        }

        override fun visitConditionalExpression(node: ConditionalExpressionTree, p: Void?): Void? {
            res.complexity++
            return super.visitConditionalExpression(node, p)
        }

        override fun visitBinary(node: BinaryTree, p: Void?): Void? {
            val k = node.kind
            if (k == Tree.Kind.CONDITIONAL_AND || k == Tree.Kind.CONDITIONAL_OR) {
                res.complexity++
            }
            return super.visitBinary(node, p)
        }

        override fun visitMethodInvocation(node: MethodInvocationTree, p: Void?): Void? {
            val sel = node.methodSelect
            val name = when (sel) {
                is MemberSelectTree -> sel.identifier.toString()
                is IdentifierTree -> sel.name.toString()
                else -> ""
            }
            if (name.isNotEmpty() && !isJavaBuiltin(name)) {
                callSet.add(name)
            }
            return super.visitMethodInvocation(node, p)
        }
    }, null)

    res.callees.addAll(callSet)
    return res
}

private fun isJavaBuiltin(name: String): Boolean {
    return name == "println" || name == "print" || name == "format" ||
        name == "equals" || name == "hashCode" || name == "toString" ||
        name == "length" || name == "size" || name == "get" || name == "add"
}
