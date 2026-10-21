package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"go/ast"
	"go/parser"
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
		err := filepath.Walk(dirPath, func(path string, info os.FileInfo, err error) error {
			if err != nil {
				return nil
			}
			if info.IsDir() {
				name := info.Name()
				if strings.HasPrefix(name, ".") || name == "vendor" || name == "node_modules" || name == "bin" || name == "obj" || name == "target" || name == "dist" || name == "build" || name == "packages" || name == "venv" {
					return filepath.SkipDir
				}
				return nil
			}
			if strings.HasSuffix(path, ".go") && !strings.HasSuffix(path, "_test.go") {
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

			sig := fmt.Sprintf("type %s %s", typeSpec.Name.Name, symType)
			symbols = append(symbols, SymbolRecord{
				File:                 normPath,
				SymbolName:           typeSpec.Name.Name,
				SymbolType:           symType,
				LineRange:            [2]int{startPos.Line, endPos.Line},
				Signature:            sig,
				Docstring:            doc,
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
			receiverName = exprToString(recvType)
			symName = fmt.Sprintf("%s.%s", receiverName, fnDecl.Name.Name)
		}

		// Compute signature
		sig := formatFuncSignature(fnDecl, receiverName)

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

func exprToString(expr ast.Expr) string {
	switch t := expr.(type) {
	case *ast.Ident:
		return t.Name
	case *ast.StarExpr:
		return "*" + exprToString(t.X)
	case *ast.SelectorExpr:
		return exprToString(t.X) + "." + t.Sel.Name
	default:
		return fmt.Sprintf("%T", expr)
	}
}

func formatFuncSignature(fn *ast.FuncDecl, receiver string) string {
	var parts []string
	parts = append(parts, "func")
	if receiver != "" {
		parts = append(parts, fmt.Sprintf("(%s)", receiver))
	}
	parts = append(parts, fn.Name.Name)

	var params []string
	if fn.Type.Params != nil {
		for _, p := range fn.Type.Params.List {
			typeStr := exprToString(p.Type)
			if len(p.Names) > 0 {
				var names []string
				for _, n := range p.Names {
					names = append(names, n.Name)
				}
				params = append(params, fmt.Sprintf("%s %s", strings.Join(names, ", "), typeStr))
			} else {
				params = append(params, typeStr)
			}
		}
	}

	sig := fmt.Sprintf("%s(%s)", strings.Join(parts, " "), strings.Join(params, ", "))

	if fn.Type.Results != nil && len(fn.Type.Results.List) > 0 {
		var returns []string
		for _, r := range fn.Type.Results.List {
			returns = append(returns, exprToString(r.Type))
		}
		if len(returns) == 1 {
			sig += " " + returns[0]
		} else {
			sig += fmt.Sprintf(" (%s)", strings.Join(returns, ", "))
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
