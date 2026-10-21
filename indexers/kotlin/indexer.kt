package indexer

import java.io.File

data class SymbolRecord(
    val file: String,
    val symbol_name: String,
    val symbol_type: String,
    val line_range: List<Int>,
    val signature: String,
    val docstring: String?,
    val callees: List<String>,
    val cyclomatic_complexity: Int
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
        return s.replace("\\", "\\\\")
            .replace("\"", "\\\"")
            .replace("\b", "\\b")
            .replace("\u000C", "\\f")
            .replace("\n", "\\n")
            .replace("\r", "\\r")
            .replace("\t", "\\t")
    }
}

fun main(args: Array<String>) {
    var filePath: String? = null
    var dirPath: String? = null

    var i = 0
    while (i < args.size) {
        when (args[i]) {
            "--file" -> {
                if (i + 1 < args.size) {
                    filePath = args[++i]
                }
            }
            "--dir" -> {
                if (i + 1 < args.size) {
                    dirPath = args[++i]
                }
            }
            else -> {
                if (!args[i].startsWith("--")) {
                    val f = File(args[i])
                    if (f.isDirectory) {
                        dirPath = args[i]
                    } else {
                        filePath = args[i]
                    }
                }
            }
        }
        i++
    }

    val targetFiles = mutableListOf<File>()
    if (filePath != null) {
        val f = File(filePath)
        if (f.exists()) targetFiles.add(f)
    } else if (dirPath != null) {
        collectKotlinFiles(File(dirPath), targetFiles)
    }

    val allSymbols = mutableListOf<SymbolRecord>()
    for (f in targetFiles) {
        try {
            allSymbols.addAll(indexKotlinFile(f))
        } catch (ex: Exception) {
            System.err.println("Warning: failed to index ${f.path}: ${ex.message}")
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

    print(sb.toString())
}

fun collectKotlinFiles(dir: File, out: MutableList<File>) {
    val entries = dir.listFiles() ?: return
    for (entry in entries) {
        if (entry.isDirectory) {
            val name = entry.name
            if (name.startsWith(".") || name == "build" || name == "target" || name == "node_modules" || name == "bin" || name == "obj" || name == "dist" || name == "vendor" || name == "packages" || name == "venv") {
                continue
            }
            collectKotlinFiles(entry, out)
        } else if (entry.isFile) {
            val name = entry.name
            if (name.endsWith(".kt") || name.endsWith(".kts")) {
                out.add(entry)
            }
        }
    }
}

fun indexKotlinFile(file: File): List<SymbolRecord> {
    val content = file.readText(Charsets.UTF_8)
    val lines = content.lines()
    val normPath = file.path.replace('\\', '/')
    val symbols = mutableListOf<SymbolRecord>()

    // Matches class, interface, object declarations with modifiers (data, sealed, enum, open, abstract, etc.)
    val typeRegex = Regex(
        """^[ \t]*(?:@[A-Za-z0-9_.]+(?:\([^)]*\))?[ \t]*\n[ \t]*)*""" +
        """(?:(public|private|protected|internal|abstract|open|sealed|data|enum|value|inline)\s+)*""" +
        """(class|interface|object)\s+([A-Za-z0-9_]+)(?:<[^>]+>)?(?:\s*\([^)]*\))?""",
        RegexOption.MULTILINE
    )

    // Matches fun declarations with modifiers (suspend, inline, operator, override, etc.)
    val funcRegex = Regex(
        """^[ \t]*(?:@[A-Za-z0-9_.]+(?:\([^)]*\))?[ \t]*\n[ \t]*)*""" +
        """(?:(public|private|protected|internal|override|open|abstract|suspend|inline|tailrec|operator|infix)\s+)*""" +
        """fun\s+(?:<[^>]+>\s*)?(?:([A-Za-z0-9_<>.]+)\.)?([A-Za-z0-9_]+)\s*\(([^)]*)\)""",
        RegexOption.MULTILINE
    )

    // Index Types
    for (match in typeRegex.findAll(content)) {
        val startPos = match.range.first
        val startLine = content.substring(0, startPos).count { it == '\n' } + 1
        val kind = match.groupValues[2]
        val name = match.groupValues[3]
        val rawSig = match.value.trim().split("{")[0].trim()

        val declSuffix = content.substring(startPos)
        val firstLineEnd = declSuffix.indexOf('\n')
        val firstLine = if (firstLineEnd != -1) declSuffix.substring(0, firstLineEnd) else declSuffix
        val endLine = if ("{" in firstLine || (firstLineEnd != -1 && "{" in declSuffix.substring(0, Math.min(declSuffix.length, firstLineEnd + 40)))) {
            findBraceScopeBoundary(lines, startLine - 1)
        } else {
            startLine
        }

        val doc = extractPrecedingKDoc(lines, startLine - 1)

        symbols.add(
            SymbolRecord(
                file = normPath,
                symbol_name = name,
                symbol_type = kind,
                line_range = listOf(startLine, endLine),
                signature = rawSig,
                docstring = doc,
                callees = emptyList(),
                cyclomatic_complexity = 1
            )
        )
    }

    // Index Functions
    for (match in funcRegex.findAll(content)) {
        val startPos = match.range.first
        val startLine = content.substring(0, startPos).count { it == '\n' } + 1
        val receiver = match.groupValues[2]
        val fnName = match.groupValues[3]
        val rawSig = match.value.trim().trimEnd('{').trim()

        val fullName = if (receiver.isNotEmpty()) "$receiver.$fnName" else fnName
        val symType = if (receiver.isNotEmpty()) "method" else "function"

        val endLine = findBraceScopeBoundary(lines, startLine - 1)
        val body = lines.subList(startLine - 1, Math.min(lines.size, endLine)).joinToString("\n")
        val doc = extractPrecedingKDoc(lines, startLine - 1)

        symbols.add(
            SymbolRecord(
                file = normPath,
                symbol_name = fullName,
                symbol_type = symType,
                line_range = listOf(startLine, endLine),
                signature = rawSig,
                docstring = doc,
                callees = extractCallees(body),
                cyclomatic_complexity = estimateComplexity(body)
            )
        )
    }

    return symbols
}

fun findBraceScopeBoundary(lines: List<String>, startLineIdx: Int): Int {
    var braceDepth = 0
    var foundFirst = false
    for (idx in startLineIdx until lines.size) {
        val line = lines[idx]
        for (ch in line) {
            if (ch == '{') {
                braceDepth++
                foundFirst = true
            } else if (ch == '}') {
                braceDepth--
                if (foundFirst && braceDepth <= 0) {
                    return idx + 1
                }
            }
        }
    }
    return lines.size
}

fun extractPrecedingKDoc(lines: List<String>, startLineIdx: Int): String? {
    val docs = mutableListOf<String>()
    var idx = startLineIdx - 1
    while (idx >= 0) {
        val line = lines[idx].trim()
        if (line.startsWith("///") || line.startsWith("//")) {
            val clean = line.replace(Regex("""^//[/]?\s*"""), "")
            docs.add(0, clean)
            idx--
        } else if (line.endsWith("*/")) {
            val bDocs = mutableListOf<String>()
            while (idx >= 0) {
                val bLine = lines[idx].trim()
                val bClean = bLine.replace(Regex("""^/\*+\s*|\s*\*+/\s*|^\*\s*"""), "")
                if (bClean.isNotEmpty()) {
                    bDocs.add(0, bClean)
                }
                if ("/*" in bLine) {
                    idx--
                    break
                }
                idx--
            }
            docs.addAll(0, bDocs)
        } else if (line.startsWith("@") || line.isEmpty()) {
            idx--
        } else {
            break
        }
    }
    if (docs.isEmpty()) return null
    return docs.joinToString("\n").trim().ifEmpty { null }
}

fun estimateComplexity(codeBody: String): Int {
    var base = 1
    val patterns = listOf(
        Regex("""\bif\b"""),
        Regex("""\bwhen\b"""),
        Regex("""\bwhile\b"""),
        Regex("""\bfor\b"""),
        Regex("""\bcatch\b"""),
        Regex("""(&&|\|\|)"""),
        Regex("""\?:""")
    )
    for (pat in patterns) {
        base += pat.findAll(codeBody).count()
    }
    return Math.min(base, 50)
}

fun extractCallees(codeBody: String): List<String> {
    val callRegex = Regex("""\b([A-Za-z_][A-Za-z0-9_]*)\s*\(""")
    val calls = callRegex.findAll(codeBody).map { it.groupValues[1] }.toSet()
    val keywords = setOf(
        "if", "when", "while", "for", "catch", "return", "throw",
        "super", "this", "println", "print", "listOf", "setOf", "mapOf",
        "mutableListOf", "mutableSetOf", "mutableMapOf", "apply", "let",
        "also", "run", "with", "takeIf", "takeUnless", "repeat", "lazy"
    )
    return (calls - keywords).sorted()
}
