package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"go/ast"
	"go/parser"
	"go/printer"
	"go/token"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

// SymbolRecord matches the uniform Defect Verification AST schema
type SymbolRecord struct {
	File                 string   `json:"file"`
	SymbolName           string   `json:"symbol_name"`
	SymbolType           string   `json:"symbol_type"`
	LineRange            [2]int   `json:"line_range"`
	Signature            string   `json:"signature"`
	Docstring            *string  `json:"docstring"`
	Callees              []string `json:"callees"`
	CyclomaticComplexity int      `json:"cyclomatic_complexity"`
}

func main() {
	var filePath string
	var dirPath string

	flag.StringVar(&filePath, "file", "", "Target Go source file")
	flag.StringVar(&dirPath, "dir", "", "Target directory to index recursively")
	flag.Parse()

	if filePath == "" && dirPath == "" && flag.NArg() > 0 {
		arg := flag.Arg(0)
		fi, err := os.Stat(arg)
		if err == nil {
			if fi.IsDir() {
				dirPath = arg
			} else {
				filePath = arg
			}
		} else {
			filePath = arg
		}
	}

	var filesToIndex []string
	if filePath != "" {
		filesToIndex = append(filesToIndex, filePath)
	} else if dirPath != "" {
		cleanRoot := filepath.Clean(dirPath)
		err := filepath.Walk(dirPath, func(path string, info os.FileInfo, err error) error {
			if err != nil {
				return nil
			}
			if info.IsDir() {
				if filepath.Clean(path) == cleanRoot {
					return nil
				}
				name := info.Name()
				if strings.HasPrefix(name, ".") || name == "vendor" || name == "node_modules" || name == "bin" || name == "obj" || name == "target" || name == "dist" || name == "build" || name == "venv" {
					return filepath.SkipDir
				}
				return nil
			}
			if strings.HasSuffix(path, ".go") {
				filesToIndex = append(filesToIndex, path)
			}
			return nil
		})
		if err != nil {
			fmt.Fprintf(os.Stderr, "Error walking directory: %v\n", err)
		}
	}

	allSymbols := make([]SymbolRecord, 0)
	for _, f := range filesToIndex {
		symbols, err := indexGoFile(f)
		if err == nil {
			allSymbols = append(allSymbols, symbols...)
		} else {
			fmt.Fprintf(os.Stderr, "Warning: failed to index %s: %v\n", f, err)
		}
	}

	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	if err := enc.Encode(allSymbols); err != nil {
		fmt.Fprintf(os.Stderr, "Error encoding output: %v\n", err)
		os.Exit(1)
	}
}

func indexGoFile(path string) ([]SymbolRecord, error) {
	normPath := filepath.ToSlash(path)
	src, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}

	fset := token.NewFileSet()
	node, err := parser.ParseFile(fset, path, src, parser.ParseComments)
	if err != nil {
		return nil, err
	}

	var symbols []SymbolRecord

	// Collect type declarations (structs, interfaces, type aliases)
	for _, decl := range node.Decls {
		genDecl, ok := decl.(*ast.GenDecl)
		if !ok || genDecl.Tok != token.TYPE {
			continue
		}

		var doc *string
		if genDecl.Doc != nil {
			d := strings.TrimSpace(genDecl.Doc.Text())
			if d != "" {
				doc = &d
			}
		}

		for _, spec := range genDecl.Specs {
			typeSpec, ok := spec.(*ast.TypeSpec)
			if !ok {
				continue
			}

			startPos := fset.Position(typeSpec.Pos())
			endPos := fset.Position(typeSpec.End())

			symType := "type"
			switch typeSpec.Type.(type) {
			case *ast.StructType:
				symType = "struct"
			case *ast.InterfaceType:
				symType = "interface"
			}

			specDoc := doc
			if typeSpec.Doc != nil {
				d := strings.TrimSpace(typeSpec.Doc.Text())
				if d != "" {
					specDoc = &d
				}
			}

			sig := fmt.Sprintf("type %s %s", typeSpec.Name.Name, symType)
			if typeSpec.TypeParams != nil && len(typeSpec.TypeParams.List) > 0 {
				sig = fmt.Sprintf("type %s[%s] %s", typeSpec.Name.Name, formatFieldList(fset, typeSpec.TypeParams), symType)
			}
			symbols = append(symbols, SymbolRecord{
				File:                 normPath,
				SymbolName:           typeSpec.Name.Name,
				SymbolType:           symType,
				LineRange:            [2]int{startPos.Line, endPos.Line},
				Signature:            sig,
				Docstring:            specDoc,
				Callees:              []string{},
				CyclomaticComplexity: 1,
			})
		}
	}

	// Collect functions and methods
	for _, decl := range node.Decls {
		fnDecl, ok := decl.(*ast.FuncDecl)
		if !ok {
			continue
		}

		startPos := fset.Position(fnDecl.Pos())
		endPos := fset.Position(fnDecl.End())

		var doc *string
		if fnDecl.Doc != nil {
			d := strings.TrimSpace(fnDecl.Doc.Text())
			if d != "" {
				doc = &d
			}
		}

		symName := fnDecl.Name.Name
		symType := "function"
		receiverName := ""

		if fnDecl.Recv != nil && len(fnDecl.Recv.List) > 0 {
			symType = "method"
			recvType := fnDecl.Recv.List[0].Type
			receiverName = exprToString(fset, recvType)
			symName = fmt.Sprintf("%s.%s", receiverName, fnDecl.Name.Name)
		}

		// Compute signature
		sig := formatFuncSignature(fset, fnDecl, receiverName)

		// Callees and Cyclomatic Complexity
		callees, complexity := analyzeFuncBody(fnDecl.Body)

		symbols = append(symbols, SymbolRecord{
			File:                 normPath,
			SymbolName:           symName,
			SymbolType:           symType,
			LineRange:            [2]int{startPos.Line, endPos.Line},
			Signature:            sig,
			Docstring:            doc,
			Callees:              callees,
			CyclomaticComplexity: complexity,
		})
	}

	return symbols, nil
}

func exprToString(fset *token.FileSet, expr ast.Expr) string {
	if expr == nil {
		return ""
	}
	var buf bytes.Buffer
	if err := printer.Fprint(&buf, fset, expr); err != nil {
		return fmt.Sprintf("%T", expr)
	}
	s := strings.TrimSpace(buf.String())
	if strings.ContainsAny(s, "\n\r\t") {
		lines := strings.Split(s, "\n")
		for i, l := range lines {
			lines[i] = strings.TrimSpace(l)
		}
		s = strings.Join(lines, " ")
	}
	return s
}

func formatFieldList(fset *token.FileSet, fields *ast.FieldList) string {
	if fields == nil || len(fields.List) == 0 {
		return ""
	}
	var items []string
	for _, field := range fields.List {
		typeStr := exprToString(fset, field.Type)
		if len(field.Names) > 0 {
			var names []string
			for _, n := range field.Names {
				names = append(names, n.Name)
			}
			items = append(items, fmt.Sprintf("%s %s", strings.Join(names, ", "), typeStr))
		} else {
			items = append(items, typeStr)
		}
	}
	return strings.Join(items, ", ")
}

func formatFuncSignature(fset *token.FileSet, fn *ast.FuncDecl, receiver string) string {
	var parts []string
	parts = append(parts, "func")
	if receiver != "" {
		parts = append(parts, fmt.Sprintf("(%s)", receiver))
	}
	fnName := fn.Name.Name
	if fn.Type.TypeParams != nil && len(fn.Type.TypeParams.List) > 0 {
		fnName = fmt.Sprintf("%s[%s]", fnName, formatFieldList(fset, fn.Type.TypeParams))
	}
	parts = append(parts, fnName)

	paramsStr := formatFieldList(fset, fn.Type.Params)
	sig := fmt.Sprintf("%s(%s)", strings.Join(parts, " "), paramsStr)

	if fn.Type.Results != nil && len(fn.Type.Results.List) > 0 {
		if len(fn.Type.Results.List) == 1 && len(fn.Type.Results.List[0].Names) == 0 {
			sig += " " + exprToString(fset, fn.Type.Results.List[0].Type)
		} else {
			sig += fmt.Sprintf(" (%s)", formatFieldList(fset, fn.Type.Results))
		}
	}

	return sig
}

func analyzeFuncBody(body *ast.BlockStmt) ([]string, int) {
	if body == nil {
		return []string{}, 1
	}

	calleesMap := make(map[string]bool)
	complexity := 1

	ast.Inspect(body, func(n ast.Node) bool {
		if n == nil {
			return true
		}

		switch node := n.(type) {
		case *ast.IfStmt:
			complexity++
		case *ast.ForStmt, *ast.RangeStmt:
			complexity++
		case *ast.CaseClause:
			if len(node.List) > 0 {
				complexity++
			}
		case *ast.CommClause:
			if node.Comm != nil {
				complexity++
			}
		case *ast.BinaryExpr:
			if node.Op == token.LAND || node.Op == token.LOR {
				complexity++
			}
		case *ast.CallExpr:
			name := getCallTargetName(node.Fun)
			if name != "" && !isBuiltinOrKeyword(name) {
				calleesMap[name] = true
			}
		}
		return true
	})

	callees := make([]string, 0, len(calleesMap))
	for c := range calleesMap {
		callees = append(callees, c)
	}
	sort.Strings(callees)

	return callees, complexity
}

func getCallTargetName(fun ast.Expr) string {
	switch f := fun.(type) {
	case *ast.Ident:
		return f.Name
	case *ast.SelectorExpr:
		return f.Sel.Name
	case *ast.IndexExpr:
		return getCallTargetName(f.X)
	case *ast.IndexListExpr:
		return getCallTargetName(f.X)
	default:
		return ""
	}
}

func isBuiltinOrKeyword(name string) bool {
	switch name {
	case "append", "cap", "close", "complex", "copy", "delete", "imag", "len",
		"make", "new", "panic", "print", "println", "real", "recover":
		return true
	default:
		return false
	}
}
