package indexer

import java.io.File
import java.io.PrintStream
import java.nio.charset.StandardCharsets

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

    val utf8Out = PrintStream(System.out, true, StandardCharsets.UTF_8)
    utf8Out.print(sb.toString())
    utf8Out.flush()
}

fun collectKotlinFiles(dir: File, out: MutableList<File>) {
    val entries = dir.listFiles() ?: return
    for (entry in entries) {
        if (entry.isDirectory) {
            val name = entry.name
            if (name.startsWith(".") || name == "build" || name == "target" || name == "node_modules" || name == "bin" || name == "obj" || name == "dist" || name == "vendor" || name == "venv") {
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

private data class TypeScope(
    val simpleName: String,
    val qualifiedName: String,
    val bodyStart: Int,
    val bodyEnd: Int
)

private const val RAW_STR_OPEN = '\u0002'
private const val RAW_STR_CLOSE = '\u0003'

/**
 * Masks comments with spaces and string/char literals with inert non-whitespace
 * placeholders ('0', plus RAW_STR_OPEN/RAW_STR_CLOSE sentinels for multiline raw
 * strings) while preserving every '\r' and '\n' so character offsets and 1-based
 * line numbers remain identical to the original source.
 */
fun maskCommentsAndStrings(src: String): String {
    val n = src.length
    val out = CharArray(n)
    var i = 0
    while (i < n) {
        val c = src[i]
        // Single-line comment // ...
        if (c == '/' && i + 1 < n && src[i + 1] == '/') {
            out[i] = ' '
            out[i + 1] = ' '
            i += 2
            while (i < n && src[i] != '\n' && src[i] != '\r') {
                out[i] = ' '
                i++
            }
            continue
        }
        // Nested block comment /* ... */
        if (c == '/' && i + 1 < n && src[i + 1] == '*') {
            var depth = 1
            out[i] = ' '
            out[i + 1] = ' '
            i += 2
            while (i < n && depth > 0) {
                if (src[i] == '/' && i + 1 < n && src[i + 1] == '*') {
                    depth++
                    out[i] = ' '
                    out[i + 1] = ' '
                    i += 2
                } else if (src[i] == '*' && i + 1 < n && src[i + 1] == '/') {
                    depth--
                    out[i] = ' '
                    out[i + 1] = ' '
                    i += 2
                } else {
                    out[i] = if (src[i] == '\n' || src[i] == '\r') src[i] else ' '
                    i++
                }
            }
            continue
        }
        // Raw multiline string """ ... """
        if (c == '"' && i + 2 < n && src[i + 1] == '"' && src[i + 2] == '"') {
            out[i] = RAW_STR_OPEN
            out[i + 1] = '0'
            out[i + 2] = '0'
            i += 3
            while (i < n) {
                if (src[i] == '"' && i + 2 < n && src[i + 1] == '"' && src[i + 2] == '"') {
                    // Handle runs of 4+ quotes where the final 3 close the raw string.
                    while (i + 3 < n && src[i + 3] == '"') {
                        out[i] = '0'
                        i++
                    }
                    out[i] = '0'
                    out[i + 1] = '0'
                    out[i + 2] = RAW_STR_CLOSE
                    i += 3
                    break
                }
                out[i] = if (src[i] == '\n' || src[i] == '\r') src[i] else '0'
                i++
            }
            continue
        }
        // Regular string literal "..."
        if (c == '"') {
            out[i] = '0'
            i++
            while (i < n) {
                val ch = src[i]
                if (ch == '\\' && i + 1 < n) {
                    out[i] = '0'
                    out[i + 1] = if (src[i + 1] == '\n' || src[i + 1] == '\r') src[i + 1] else '0'
                    i += 2
                } else if (ch == '"') {
                    out[i] = '0'
                    i++
                    break
                } else if (ch == '\n' || ch == '\r') {
                    out[i] = ch
                    i++
                    break
                } else {
                    out[i] = '0'
                    i++
                }
            }
            continue
        }
        // Char literal '...'
        if (c == '\'') {
            out[i] = '0'
            i++
            while (i < n) {
                val ch = src[i]
                if (ch == '\\' && i + 1 < n) {
                    out[i] = '0'
                    out[i + 1] = if (src[i + 1] == '\n' || src[i + 1] == '\r') src[i + 1] else '0'
                    i += 2
                } else if (ch == '\'') {
                    out[i] = '0'
                    i++
                    break
                } else if (ch == '\n' || ch == '\r') {
                    out[i] = ch
                    i++
                    break
                } else {
                    out[i] = '0'
                    i++
                }
            }
            continue
        }
        out[i] = c
        i++
    }
    return String(out)
}

private fun lineNumberAt(text: String, offset: Int): Int {
    val clamped = offset.coerceIn(0, text.length)
    var line = 1
    for (i in 0 until clamped) {
        if (text[i] == '\n') line++
    }
    return line
}

private fun findMatchingDelimiter(masked: String, openIdx: Int, openCh: Char, closeCh: Char): Int {
    if (openIdx < 0 || openIdx >= masked.length || masked[openIdx] != openCh) return -1
    var depth = 0
    for (i in openIdx until masked.length) {
        when (masked[i]) {
            openCh -> depth++
            closeCh -> {
                depth--
                if (depth == 0) return i
            }
        }
    }
    return -1
}

private fun skipWhitespace(text: String, start: Int): Int {
    var i = start
    while (i < text.length && text[i].isWhitespace()) i++
    return i
}

private fun skipHorizontalWhitespace(text: String, start: Int): Int {
    var i = start
    while (i < text.length && (text[i] == ' ' || text[i] == '\t')) i++
    return i
}

/**
 * Scans forward from after a type declaration name to find the end of its header and its optional '{' body.
 * Returns Pair(headerEndOffset, openBraceIdxOrMinusOne).
 */
private fun scanTypeHeaderAndBodyOpen(masked: String, afterNameIdx: Int): Pair<Int, Int> {
    var i = afterNameIdx
    val n = masked.length
    var parenDepth = 0
    var angleDepth = 0
    var bracketDepth = 0
    var sawColon = false
    var lastNonWs = afterNameIdx

    while (i < n) {
        val ch = masked[i]
        when (ch) {
            '(' -> {
                parenDepth++
                lastNonWs = i + 1
            }
            ')' -> {
                if (parenDepth > 0) parenDepth--
                lastNonWs = i + 1
            }
            '<' -> {
                if (parenDepth == 0 && bracketDepth == 0) {
                    angleDepth++
                }
                lastNonWs = i + 1
            }
            '>' -> {
                if (parenDepth == 0 && bracketDepth == 0 && angleDepth > 0 && !(i > 0 && masked[i - 1] == '-')) {
                    angleDepth--
                }
                lastNonWs = i + 1
            }
            '[' -> {
                bracketDepth++
                lastNonWs = i + 1
            }
            ']' -> {
                if (bracketDepth > 0) bracketDepth--
                lastNonWs = i + 1
            }
            '{' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    return Pair(lastNonWs, i)
                }
            }
            '}' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    return Pair(lastNonWs, -1)
                }
            }
            ':' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    sawColon = true
                }
                lastNonWs = i + 1
            }
            '\n' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    val nextIdx = skipWhitespace(masked, i + 1)
                    if (nextIdx >= n) {
                        return Pair(lastNonWs, -1)
                    }
                    val nextChar = masked[nextIdx]
                    val prevChar = if (lastNonWs > 0) masked[lastNonWs - 1] else ' '
                    val continues = nextChar == '{' || nextChar == ':' || nextChar == '(' ||
                        prevChar == ',' || prevChar == ':' ||
                        masked.startsWith("where", nextIdx) ||
                        (sawColon && (prevChar == ',' || nextChar == ','))
                    if (!continues) {
                        return Pair(lastNonWs, -1)
                    }
                }
            }
            else -> {
                if (!ch.isWhitespace()) {
                    lastNonWs = i + 1
                }
            }
        }
        i++
    }
    return Pair(lastNonWs, -1)
}

/**
 * Scans forward from after the closing ')' of a function parameter list to locate either:
 * - a block body '{'
 * - a single-expression body '='
 * - or end-of-declaration (abstract / interface method without body).
 * Returns Triple(sigEndOffset, delimiterCharOrNull, delimiterIdxOrMinusOne).
 */
private fun scanFuncPostParams(masked: String, afterCloseParenIdx: Int): Triple<Int, Char?, Int> {
    var i = afterCloseParenIdx
    val n = masked.length
    var parenDepth = 0
    var angleDepth = 0
    var bracketDepth = 0
    var lastNonWs = afterCloseParenIdx

    while (i < n) {
        val ch = masked[i]
        when (ch) {
            '(' -> {
                parenDepth++
                lastNonWs = i + 1
            }
            ')' -> {
                if (parenDepth > 0) parenDepth--
                lastNonWs = i + 1
            }
            '<' -> {
                if (parenDepth == 0 && bracketDepth == 0) {
                    angleDepth++
                }
                lastNonWs = i + 1
            }
            '>' -> {
                if (parenDepth == 0 && bracketDepth == 0 && angleDepth > 0 && !(i > 0 && masked[i - 1] == '-')) {
                    angleDepth--
                }
                lastNonWs = i + 1
            }
            '[' -> {
                bracketDepth++
                lastNonWs = i + 1
            }
            ']' -> {
                if (bracketDepth > 0) bracketDepth--
                lastNonWs = i + 1
            }
            '{' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    return Triple(lastNonWs, '{', i)
                }
            }
            '=' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    if (i + 1 < n && masked[i + 1] == '=') {
                        i += 2
                        continue
                    }
                    return Triple(lastNonWs, '=', i)
                }
            }
            '}' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    return Triple(lastNonWs, null, -1)
                }
            }
            '\n' -> {
                if (parenDepth == 0 && angleDepth == 0 && bracketDepth == 0) {
                    val nextIdx = skipWhitespace(masked, i + 1)
                    if (nextIdx >= n) {
                        return Triple(lastNonWs, null, -1)
                    }
                    val nextChar = masked[nextIdx]
                    val prevChar = if (lastNonWs > 0) masked[lastNonWs - 1] else ' '
                    val continues = nextChar == '{' || nextChar == '=' || nextChar == ':' ||
                        prevChar == ':' || prevChar == ',' ||
                        masked.startsWith("where", nextIdx)
                    if (!continues) {
                        return Triple(lastNonWs, null, -1)
                    }
                }
            }
            else -> {
                if (!ch.isWhitespace()) {
                    lastNonWs = i + 1
                }
            }
        }
        i++
    }
    return Triple(lastNonWs, null, -1)
}

/**
 * Finds the exclusive end offset of a single-expression function body starting after '='.
 */
private fun findSingleExpressionEnd(masked: String, exprStartIdx: Int): Int {
    val n = masked.length
    var i = skipWhitespace(masked, exprStartIdx)
    if (i >= n) return exprStartIdx

    var braceDepth = 0
    var parenDepth = 0
    var bracketDepth = 0
    var inRawString = false
    var lastNonWs = i

    while (i < n) {
        val ch = masked[i]
        when (ch) {
            RAW_STR_OPEN -> {
                inRawString = true
                lastNonWs = i + 1
            }
            RAW_STR_CLOSE -> {
                inRawString = false
                lastNonWs = i + 1
            }
            '{' -> {
                if (!inRawString) braceDepth++
                lastNonWs = i + 1
            }
            '}' -> {
                if (!inRawString) {
                    if (braceDepth == 0 && parenDepth == 0 && bracketDepth == 0) {
                        // Hit enclosing class/block closing brace on the same line.
                        return lastNonWs
                    }
                    if (braceDepth > 0) braceDepth--
                }
                lastNonWs = i + 1
            }
            '(' -> {
                if (!inRawString) parenDepth++
                lastNonWs = i + 1
            }
            ')' -> {
                if (!inRawString && parenDepth > 0) parenDepth--
                lastNonWs = i + 1
            }
            '[' -> {
                if (!inRawString) bracketDepth++
                lastNonWs = i + 1
            }
            ']' -> {
                if (!inRawString && bracketDepth > 0) bracketDepth--
                lastNonWs = i + 1
            }
            '\n' -> {
                if (!inRawString && braceDepth == 0 && parenDepth == 0 && bracketDepth == 0) {
                    val lineTail = masked.substring(0, lastNonWs).trimEnd()
                    val endsWithContinuation = lineTail.endsWith("+") || lineTail.endsWith("-") ||
                        lineTail.endsWith("*") || lineTail.endsWith("/") || lineTail.endsWith("%") ||
                        lineTail.endsWith("&&") || lineTail.endsWith("||") || lineTail.endsWith("?:") ||
                        lineTail.endsWith("?.") || lineTail.endsWith(".") || lineTail.endsWith(",") ||
                        lineTail.endsWith("->") || lineTail.endsWith("=") ||
                        Regex("""\belse$""").containsMatchIn(lineTail)

                    val nextIdx = skipHorizontalWhitespace(masked, i + 1)
                    val nextLineEndsAtEof = nextIdx >= n
                    val nextLineIsBlank = !nextLineEndsAtEof && (masked[nextIdx] == '\n' || masked[nextIdx] == '\r')
                    val nextStartsContinuation = if (!nextLineEndsAtEof && !nextLineIsBlank) {
                        val rest = masked.substring(nextIdx)
                        rest.startsWith(".") || rest.startsWith("?.") || rest.startsWith("?:") ||
                            rest.startsWith("&&") || rest.startsWith("||") ||
                            rest.startsWith("+") || rest.startsWith("-") ||
                            Regex("""^else\b""").containsMatchIn(rest)
                    } else {
                        false
                    }

                    if (!endsWithContinuation && !nextStartsContinuation) {
                        return lastNonWs
                    }
                }
            }
            else -> {
                if (!ch.isWhitespace()) {
                    lastNonWs = i + 1
                }
            }
        }
        i++
    }
    return lastNonWs
}

fun indexKotlinFile(file: File): List<SymbolRecord> {
    val content = file.readText(StandardCharsets.UTF_8).removePrefix("\uFEFF")
    val masked = maskCommentsAndStrings(content)
    val origLines = content.lines()
    val normPath = file.path.replace('\\', '/')
    val symbols = mutableListOf<SymbolRecord>()

    // Matches class, interface, object, and companion object declarations (supporting CRLF and annotations)
    val typeRegex = Regex(
        """^[ \t]*(?:@[A-Za-z0-9_.]+(?:\((?:[^()]|\([^()]*\))*\))?[ \t]*(?:\r?\n[ \t]*|[ \t]+))*""" +
        """(?:(?:public|private|protected|internal|abstract|open|sealed|data|enum|value|inline|inner|annotation|expect|actual|fun)[ \t]+)*""" +
        """(?:(companion)[ \t]+(object)(?:[ \t]+([A-Za-z_][A-Za-z0-9_]*))?|(class|interface|object)[ \t]+([A-Za-z_][A-Za-z0-9_]*))""",
        RegexOption.MULTILINE
    )

    // Matches fun declaration header up to opening '(' (parameters scanned with balanced parens)
    val funcRegex = Regex(
        """^[ \t]*(?:@[A-Za-z0-9_.]+(?:\((?:[^()]|\([^()]*\))*\))?[ \t]*(?:\r?\n[ \t]*|[ \t]+))*""" +
        """(?:(?:public|private|protected|internal|override|open|abstract|final|suspend|inline|tailrec|operator|infix|external|expect|actual)[ \t]+)*""" +
        """fun[ \t]+(?:<(?:[^<>]|<[^<>]*>)+>[ \t]*)?(?:([A-Za-z_][A-Za-z0-9_.?]*(?:<(?:[^<>]|<[^<>]*>)+>)?(?:\?)?)\.)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*\(""",
        RegexOption.MULTILINE
    )

    val typeScopes = mutableListOf<TypeScope>()

    // Index Types (including companion objects) and record their brace-delimited scopes
    for (match in typeRegex.findAll(masked)) {
        val startPos = match.range.first
        val startLine = lineNumberAt(content, startPos)
        val isCompanion = match.groupValues[1].isNotEmpty()
        val kind = if (isCompanion) "object" else match.groupValues[4]
        val simpleName = if (isCompanion) {
            match.groupValues[3].ifEmpty { "Companion" }
        } else {
            match.groupValues[5]
        }

        val enclosingTypes = typeScopes
            .filter { it.bodyStart < startPos && startPos < it.bodyEnd }
            .sortedBy { it.bodyStart }
        val qualifiedName = if (enclosingTypes.isNotEmpty()) {
            enclosingTypes.joinToString(".") { it.simpleName } + "." + simpleName
        } else {
            simpleName
        }

        val (headerEnd, openBraceIdx) = scanTypeHeaderAndBodyOpen(masked, match.range.last + 1)
        val rawSig = content.substring(startPos, headerEnd.coerceAtLeast(startPos))
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .trim()

        val endLine: Int
        if (openBraceIdx != -1) {
            val closeBraceIdx = findMatchingDelimiter(masked, openBraceIdx, '{', '}')
            val bodyEnd = if (closeBraceIdx != -1) closeBraceIdx else masked.length
            endLine = lineNumberAt(content, bodyEnd)
            typeScopes.add(TypeScope(simpleName, qualifiedName, openBraceIdx, bodyEnd))
        } else {
            endLine = lineNumberAt(content, (headerEnd - 1).coerceAtLeast(startPos))
        }

        val doc = extractPrecedingKDoc(origLines, startLine - 1)

        symbols.add(
            SymbolRecord(
                file = normPath,
                symbol_name = qualifiedName,
                symbol_type = kind,
                line_range = listOf(startLine, endLine),
                signature = rawSig,
                docstring = doc,
                callees = emptyList(),
                cyclomatic_complexity = 1
            )
        )
    }

    // Index Functions with balanced-paren signatures, single-expression support, and enclosing class qualification
    for (match in funcRegex.findAll(masked)) {
        val startPos = match.range.first
        val startLine = lineNumberAt(content, startPos)
        val receiver = match.groupValues[1]
        val fnName = match.groupValues[2]
        val openParenIdx = match.range.last
        val closeParenIdx = findMatchingDelimiter(masked, openParenIdx, '(', ')')
        if (closeParenIdx == -1) continue

        val (sigEnd, delim, delimIdx) = scanFuncPostParams(masked, closeParenIdx + 1)
        val rawSig = content.substring(startPos, sigEnd.coerceAtLeast(closeParenIdx + 1))
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .trim()

        val enclosingTypes = typeScopes
            .filter { it.bodyStart < startPos && startPos < it.bodyEnd }
            .sortedBy { it.bodyStart }
        val enclosingPrefix = enclosingTypes.joinToString(".") { it.simpleName }

        val fullName = buildString {
            if (enclosingPrefix.isNotEmpty()) {
                append(enclosingPrefix).append('.')
            }
            if (receiver.isNotEmpty()) {
                append(receiver).append('.')
            }
            append(fnName)
        }
        val symType = if (enclosingPrefix.isNotEmpty() || receiver.isNotEmpty()) "method" else "function"

        val endLine: Int
        val bodyMasked: String
        when (delim) {
            '{' -> {
                val closeBraceIdx = findMatchingDelimiter(masked, delimIdx, '{', '}')
                val bodyEnd = if (closeBraceIdx != -1) closeBraceIdx else masked.length
                endLine = lineNumberAt(content, bodyEnd)
                bodyMasked = masked.substring(delimIdx + 1, bodyEnd)
            }
            '=' -> {
                val exprEnd = findSingleExpressionEnd(masked, delimIdx + 1)
                endLine = lineNumberAt(content, (exprEnd - 1).coerceAtLeast(delimIdx))
                bodyMasked = masked.substring(delimIdx + 1, exprEnd.coerceAtLeast(delimIdx + 1))
            }
            else -> {
                endLine = lineNumberAt(content, (sigEnd - 1).coerceAtLeast(closeParenIdx))
                bodyMasked = ""
            }
        }

        val doc = extractPrecedingKDoc(origLines, startLine - 1)

        symbols.add(
            SymbolRecord(
                file = normPath,
                symbol_name = fullName,
                symbol_type = symType,
                line_range = listOf(startLine, endLine),
                signature = rawSig,
                docstring = doc,
                callees = extractCallees(bodyMasked),
                cyclomatic_complexity = estimateComplexity(bodyMasked)
            )
        )
    }

    return symbols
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
