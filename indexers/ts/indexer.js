#!/usr/bin/env node
const fs = require('fs');
const path = require('path');
const ts = require('typescript');

function main() {
    const args = process.argv.slice(2);
    let filePath = null;
    let dirPath = null;

    for (let i = 0; i < args.length; i++) {
        if (args[i] === '--file' && i + 1 < args.length) {
            filePath = args[++i];
        } else if (args[i] === '--dir' && i + 1 < args.length) {
            dirPath = args[++i];
        } else if (!args[i].startsWith('--')) {
            try {
                const stat = fs.statSync(args[i]);
                if (stat.isDirectory()) {
                    dirPath = args[i];
                } else {
                    filePath = args[i];
                }
            } catch {
                filePath = args[i];
            }
        }
    }

    const files = [];
    if (filePath && fs.existsSync(filePath)) {
        files.push(filePath);
    } else if (dirPath && fs.existsSync(dirPath)) {
        collectFiles(dirPath, files);
    }

    const allSymbols = [];
    for (const f of files) {
        try {
            const syms = indexSourceFile(f);
            allSymbols.push(...syms);
        } catch (err) {
            console.error(`Warning: failed to index ${f}: ${err.message}`);
        }
    }

    console.log(JSON.stringify(allSymbols, null, 2));
}

function collectFiles(dir, out) {
    const allowedExts = new Set(['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.mts', '.cts']);
    const entries = fs.readdirSync(dir, { withFileTypes: true });

    for (const entry of entries) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) {
            if (entry.name.startsWith('.') || entry.name === 'node_modules' || entry.name === 'dist' || entry.name === 'build' || entry.name === 'bin' || entry.name === 'obj' || entry.name === 'target' || entry.name === 'vendor' || entry.name === 'venv') {
                continue;
            }
            collectFiles(full, out);
        } else if (entry.isFile()) {
            const ext = path.extname(entry.name).toLowerCase();
            if (allowedExts.has(ext) && !entry.name.endsWith('.d.ts')) {
                out.push(full);
            }
        }
    }
}

function indexSourceFile(filePath) {
    const content = fs.readFileSync(filePath, 'utf8');
    const normPath = filePath.replace(/\\/g, '/');

    const sourceFile = ts.createSourceFile(
        filePath,
        content,
        ts.ScriptTarget.Latest,
        true
    );

    const symbols = [];

    function getDocstring(node) {
        const fullText = sourceFile.getFullText();
        const comments = ts.getLeadingCommentRanges(fullText, node.getFullStart()) || [];
        const docComments = [];
        for (const c of comments) {
            const text = fullText.slice(c.pos, c.end).trim();
            if (text.startsWith('/**') || text.startsWith('//') || text.startsWith('/*')) {
                const cleaned = text
                    .replace(/^\/\*\*?/, '')
                    .replace(/\*\/$/, '')
                    .replace(/^\/\/\s*/, '')
                    .replace(/^\s*\*\s?/gm, '')
                    .trim();
                if (cleaned) docComments.push(cleaned);
            }
        }
        return docComments.length > 0 ? docComments.join('\n') : null;
    }

    function calculateComplexity(node) {
        let complexity = 1;
        function walk(n) {
            switch (n.kind) {
                case ts.SyntaxKind.IfStatement:
                case ts.SyntaxKind.WhileStatement:
                case ts.SyntaxKind.ForStatement:
                case ts.SyntaxKind.ForOfStatement:
                case ts.SyntaxKind.ForInStatement:
                case ts.SyntaxKind.DoStatement:
                case ts.SyntaxKind.CaseClause:
                case ts.SyntaxKind.ConditionalExpression:
                case ts.SyntaxKind.CatchClause:
                    complexity++;
                    break;
                case ts.SyntaxKind.BinaryExpression:
                    if (
                        n.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken ||
                        n.operatorToken.kind === ts.SyntaxKind.BarBarToken ||
                        n.operatorToken.kind === ts.SyntaxKind.QuestionQuestionToken
                    ) {
                        complexity++;
                    }
                    break;
            }
            ts.forEachChild(n, walk);
        }
        walk(node);
        return complexity;
    }

    function extractCallees(node) {
        const callees = new Set();
        function walk(n) {
            if (ts.isCallExpression(n)) {
                let name = '';
                if (ts.isIdentifier(n.expression)) {
                    name = n.expression.text;
                } else if (ts.isPropertyAccessExpression(n.expression)) {
                    name = n.expression.name.text;
                }
                if (name && !isBuiltinJs(name)) {
                    callees.add(name);
                }
            }
            ts.forEachChild(n, walk);
        }
        walk(node);
        return Array.from(callees).sort();
    }

    function isBuiltinJs(name) {
        const builtins = new Set([
            'log', 'warn', 'error', 'info', 'debug', 'push', 'pop', 'shift', 'unshift',
            'slice', 'splice', 'map', 'filter', 'reduce', 'forEach', 'find', 'includes',
            'join', 'split', 'trim', 'replace', 'replaceAll', 'match', 'test', 'stringify',
            'parse', 'then', 'catch', 'finally', 'resolve', 'reject', 'toString', 'valueOf'
        ]);
        return builtins.has(name);
    }

    function extractSignature(node) {
        const fullText = sourceFile.getFullText();
        if (node.body) {
            return fullText.slice(node.getStart(sourceFile), node.body.getStart(sourceFile)).trim();
        }
        return node.getText(sourceFile).trim();
    }

    function extractCallableSignature(init) {
        const fullText = sourceFile.getFullText();
        if (init.body) {
            return fullText.slice(init.getStart(sourceFile), init.body.getStart(sourceFile)).trim();
        }
        return init.getText(sourceFile).trim();
    }

    function visit(node, parentScope) {
        const startPos = sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile));
        const endPos = sourceFile.getLineAndCharacterOfPosition(node.getEnd());
        const startLine = startPos.line + 1;
        const endLine = endPos.line + 1;

        if (ts.isClassDeclaration(node)) {
            const className = node.name ? node.name.text : 'AnonymousClass';
            const fullName = parentScope ? `${parentScope}.${className}` : className;
            const sig = `class ${className}` + (node.heritageClauses ? ' ' + node.heritageClauses.map(h => h.getText(sourceFile)).join(' ') : '');
            symbols.push({
                file: normPath,
                symbol_name: fullName,
                symbol_type: 'class',
                line_range: [startLine, endLine],
                signature: sig,
                docstring: getDocstring(node),
                callees: [],
                cyclomatic_complexity: 1
            });
            ts.forEachChild(node, child => visit(child, fullName));
            return;
        }

        if (ts.isInterfaceDeclaration(node)) {
            const ifaceName = node.name.text;
            const sig = `interface ${ifaceName}` + (node.heritageClauses ? ' ' + node.heritageClauses.map(h => h.getText(sourceFile)).join(' ') : '');
            symbols.push({
                file: normPath,
                symbol_name: ifaceName,
                symbol_type: 'interface',
                line_range: [startLine, endLine],
                signature: sig,
                docstring: getDocstring(node),
                callees: [],
                cyclomatic_complexity: 1
            });
            return;
        }

        if (ts.isTypeAliasDeclaration(node)) {
            const typeName = node.name.text;
            symbols.push({
                file: normPath,
                symbol_name: typeName,
                symbol_type: 'type',
                line_range: [startLine, endLine],
                signature: `type ${typeName} = ...`,
                docstring: getDocstring(node),
                callees: [],
                cyclomatic_complexity: 1
            });
            return;
        }

        if (ts.isEnumDeclaration(node)) {
            const enumName = node.name.text;
            symbols.push({
                file: normPath,
                symbol_name: enumName,
                symbol_type: 'enum',
                line_range: [startLine, endLine],
                signature: `enum ${enumName}`,
                docstring: getDocstring(node),
                callees: [],
                cyclomatic_complexity: 1
            });
            return;
        }

        if (ts.isFunctionDeclaration(node) && node.name) {
            const fnName = node.name.text;
            const fullName = parentScope ? `${parentScope}.${fnName}` : fnName;
            const sig = extractSignature(node);
            symbols.push({
                file: normPath,
                symbol_name: fullName,
                symbol_type: 'function',
                line_range: [startLine, endLine],
                signature: sig,
                docstring: getDocstring(node),
                callees: extractCallees(node.body || node),
                cyclomatic_complexity: calculateComplexity(node.body || node)
            });
            return;
        }

        if (ts.isMethodDeclaration(node) || ts.isConstructorDeclaration(node)) {
            const isConstructor = ts.isConstructorDeclaration(node);
            const mName = isConstructor ? 'constructor' : (node.name ? node.name.getText(sourceFile) : 'method');
            const fullName = parentScope ? `${parentScope}.${mName}` : mName;
            const sig = extractSignature(node);
            symbols.push({
                file: normPath,
                symbol_name: fullName,
                symbol_type: isConstructor ? 'constructor' : 'method',
                line_range: [startLine, endLine],
                signature: sig,
                docstring: getDocstring(node),
                callees: extractCallees(node.body || node),
                cyclomatic_complexity: calculateComplexity(node.body || node)
            });
            return;
        }

        if (ts.isGetAccessorDeclaration(node) || ts.isSetAccessorDeclaration(node)) {
            const isGetter = ts.isGetAccessorDeclaration(node);
            const aName = node.name ? node.name.getText(sourceFile) : (isGetter ? 'get' : 'set');
            const fullName = parentScope ? `${parentScope}.${aName}` : aName;
            const sig = extractSignature(node);
            symbols.push({
                file: normPath,
                symbol_name: fullName,
                symbol_type: isGetter ? 'getter' : 'setter',
                line_range: [startLine, endLine],
                signature: sig,
                docstring: getDocstring(node),
                callees: extractCallees(node.body || node),
                cyclomatic_complexity: calculateComplexity(node.body || node)
            });
            return;
        }

        if (ts.isPropertyDeclaration(node)) {
            if (node.initializer && (ts.isArrowFunction(node.initializer) || ts.isFunctionExpression(node.initializer))) {
                const propName = node.name ? node.name.getText(sourceFile) : 'property';
                const fullName = parentScope ? `${parentScope}.${propName}` : propName;
                const fullText = sourceFile.getFullText();
                const sig = node.initializer.body
                    ? fullText.slice(node.getStart(sourceFile), node.initializer.body.getStart(sourceFile)).trim()
                    : node.getText(sourceFile).trim();
                symbols.push({
                    file: normPath,
                    symbol_name: fullName,
                    symbol_type: 'method',
                    line_range: [startLine, endLine],
                    signature: sig,
                    docstring: getDocstring(node),
                    callees: extractCallees(node.initializer.body || node.initializer),
                    cyclomatic_complexity: calculateComplexity(node.initializer.body || node.initializer)
                });
            }
            return;
        }

        // Detect const/let/var arrow functions and function expressions: const foo = async () => ...
        if (ts.isVariableStatement(node)) {
            let handledCallable = false;
            const declKeyword = (node.declarationList.flags & ts.NodeFlags.Const)
                ? 'const'
                : (node.declarationList.flags & ts.NodeFlags.Let)
                    ? 'let'
                    : 'var';
            for (const decl of node.declarationList.declarations) {
                if (decl.initializer && (ts.isArrowFunction(decl.initializer) || ts.isFunctionExpression(decl.initializer))) {
                    handledCallable = true;
                    const varName = decl.name.getText(sourceFile);
                    const fullName = parentScope ? `${parentScope}.${varName}` : varName;
                    const sig = `${declKeyword} ${varName} = ${extractCallableSignature(decl.initializer)}`;
                    const varStart = sourceFile.getLineAndCharacterOfPosition(decl.getStart(sourceFile));
                    const varEnd = sourceFile.getLineAndCharacterOfPosition(decl.getEnd());
                    symbols.push({
                        file: normPath,
                        symbol_name: fullName,
                        symbol_type: 'function',
                        line_range: [varStart.line + 1, varEnd.line + 1],
                        signature: sig,
                        docstring: getDocstring(node),
                        callees: extractCallees(decl.initializer.body || decl.initializer),
                        cyclomatic_complexity: calculateComplexity(decl.initializer.body || decl.initializer)
                    });
                }
            }
            if (handledCallable) {
                return;
            }
        }

        ts.forEachChild(node, child => visit(child, parentScope));
    }

    visit(sourceFile, '');
    return symbols;
}

if (require.main === module) {
    main();
}
