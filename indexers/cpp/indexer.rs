use serde::Serialize;
use std::collections::BTreeSet;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use tree_sitter::{Node, Parser};

#[derive(Serialize, Debug, Clone)]
struct SymbolRecord {
    file: String,
    symbol_name: String,
    symbol_type: String,
    line_range: [usize; 2],
    signature: String,
    docstring: Option<String>,
    callees: Vec<String>,
    cyclomatic_complexity: usize,
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let mut file_path: Option<String> = None;
    let mut dir_path: Option<String> = None;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--file" => {
                if i + 1 < args.len() {
                    file_path = Some(args[i + 1].clone());
                    i += 1;
                }
            }
            "--dir" => {
                if i + 1 < args.len() {
                    dir_path = Some(args[i + 1].clone());
                    i += 1;
                }
            }
            arg if !arg.starts_with("--") => {
                let p = Path::new(arg);
                if p.is_dir() {
                    dir_path = Some(arg.to_string());
                } else {
                    file_path = Some(arg.to_string());
                }
            }
            _ => {}
        }
        i += 1;
    }

    let mut target_files: Vec<PathBuf> = Vec::new();
    if let Some(f) = file_path {
        target_files.push(PathBuf::from(f));
    } else if let Some(d) = dir_path {
        collect_cpp_files(Path::new(&d), &mut target_files);
    }

    let mut all_symbols: Vec<SymbolRecord> = Vec::new();
    for f in target_files {
        match index_cpp_file(&f) {
            Ok(mut syms) => all_symbols.append(&mut syms),
            Err(e) => eprintln!("Warning: failed to index {:?}: {}", f, e),
        }
    }

    let stdout = std::io::stdout();
    let _ = serde_json::to_writer_pretty(stdout.lock(), &all_symbols);
    println!();
}

fn collect_cpp_files(dir: &Path, out: &mut Vec<PathBuf>) {
    let extensions = ["c", "h", "cpp", "hpp", "cc", "cxx", "hxx"];
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
                if name.starts_with('.')
                    || name == "build"
                    || name == "target"
                    || name == "vendor"
                    || name == "node_modules"
                    || name == "bin"
                    || name == "obj"
                    || name == "dist"
                    || name == "venv"
                {
                    continue;
                }
                collect_cpp_files(&p, out);
            } else if p.is_file() {
                if let Some(ext) = p.extension().and_then(|e| e.to_str()) {
                    if extensions.contains(&ext.to_lowercase().as_str()) {
                        out.push(p);
                    }
                }
            }
        }
    }
}

fn index_cpp_file(path: &Path) -> Result<Vec<SymbolRecord>, Box<dyn std::error::Error>> {
    let content = fs::read_to_string(path)?;
    let norm_path = path.to_string_lossy().replace('\\', "/");
    let ext = path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("cpp")
        .to_lowercase();
    let is_c = ext == "c";

    let mut parser = Parser::new();
    if is_c {
        parser.set_language(&tree_sitter_c::LANGUAGE.into())?;
    } else {
        parser.set_language(&tree_sitter_cpp::LANGUAGE.into())?;
    }

    let tree = match parser.parse(&content, None) {
        Some(t) => t,
        None => return Ok(vec![]),
    };

    let root_node = tree.root_node();
    let source_bytes = content.as_bytes();
    let mut symbols = Vec::new();

    traverse_node(root_node, source_bytes, &norm_path, None, &mut symbols);

    Ok(symbols)
}

fn traverse_node(
    node: Node,
    source: &[u8],
    file_path: &str,
    enclosing_type: Option<&str>,
    symbols: &mut Vec<SymbolRecord>,
) {
    let kind = node.kind();
    let mut next_enclosing = enclosing_type.map(|s| s.to_string());

    match kind {
        "function_definition" => {
            if let Some(record) = parse_function(node, source, file_path, enclosing_type) {
                symbols.push(record);
            }
            // Do not recurse into function bodies for top-level symbol declarations
            return;
        }
        "declaration" | "field_declaration" => {
            parse_function_declarations(node, source, file_path, enclosing_type, symbols);
        }
        "class_specifier" | "struct_specifier" | "enum_specifier" | "union_specifier" => {
            if let Some(record) = parse_type(node, source, file_path, enclosing_type) {
                next_enclosing = Some(record.symbol_name.clone());
                symbols.push(record);
            }
        }
        _ => {}
    }

    let mut cursor = node.walk();
    for child in node.children(&mut cursor) {
        traverse_node(
            child,
            source,
            file_path,
            next_enclosing.as_deref(),
            symbols,
        );
    }
}

fn get_node_text<'a>(node: Node, source: &'a [u8]) -> &'a str {
    std::str::from_utf8(&source[node.start_byte()..node.end_byte()]).unwrap_or("")
}

fn clean_comment_text(raw: &str) -> String {
    let trimmed = raw.trim();
    if trimmed.starts_with("/*") && trimmed.ends_with("*/") {
        let inner = trimmed
            .trim_start_matches("/**")
            .trim_start_matches("/*")
            .trim_end_matches("*/");
        let lines: Vec<String> = inner
            .lines()
            .map(|l| l.trim().trim_start_matches('*').trim().to_string())
            .filter(|l| !l.is_empty())
            .collect();
        lines.join("\n")
    } else {
        trimmed
            .trim_start_matches("///")
            .trim_start_matches("//!")
            .trim_start_matches("//")
            .trim()
            .to_string()
    }
}

fn extract_doc_from_previous_sibling(node: Node, source: &[u8]) -> Option<String> {
    let target = if let Some(parent) = node.parent() {
        if parent.kind() == "template_declaration" || parent.kind() == "type_definition" {
            parent
        } else {
            node
        }
    } else {
        node
    };

    let mut current = target.prev_sibling();
    let mut docs = Vec::new();

    while let Some(prev) = current {
        if prev.kind() == "comment" {
            let text = clean_comment_text(get_node_text(prev, source));
            if !text.is_empty() {
                docs.insert(0, text);
            }
            current = prev.prev_sibling();
        } else {
            break;
        }
    }

    if docs.is_empty() {
        None
    } else {
        Some(docs.join("\n"))
    }
}

fn extract_declared_function_name(
    mut decl_opt: Option<Node>,
    source: &[u8],
    require_function_declarator: bool,
) -> Option<String> {
    let mut saw_func_decl = false;

    while let Some(decl) = decl_opt {
        match decl.kind() {
            "function_declarator" => {
                saw_func_decl = true;
                if let Some(sub) = decl.child_by_field_name("declarator") {
                    // Distinguish function pointer variables like `void (*fp)(int);`
                    // from actual function declarations like `void *foo(int);`.
                    if require_function_declarator && sub.kind() == "parenthesized_declarator" {
                        let mut inner = sub.named_child(0);
                        while let Some(n) = inner {
                            if n.kind() == "pointer_declarator"
                                || n.kind() == "abstract_pointer_declarator"
                                || n.kind() == "reference_declarator"
                            {
                                return None;
                            }
                            inner = n.named_child(0);
                        }
                    }
                    decl_opt = Some(sub);
                } else {
                    let name = get_node_text(decl, source).trim().to_string();
                    return if name.is_empty() { None } else { Some(name) };
                }
            }
            "qualified_identifier"
            | "identifier"
            | "field_identifier"
            | "destructor_name"
            | "operator_name" => {
                if require_function_declarator && !saw_func_decl {
                    return None;
                }
                let name = get_node_text(decl, source).trim().to_string();
                return if name.is_empty() { None } else { Some(name) };
            }
            "pointer_declarator"
            | "reference_declarator"
            | "parenthesized_declarator"
            | "attributed_declarator"
            | "init_declarator" => {
                decl_opt = decl
                    .child_by_field_name("declarator")
                    .or_else(|| decl.named_child(0));
            }
            "template_function" => {
                if require_function_declarator && !saw_func_decl {
                    return None;
                }
                let name = if let Some(sub) = decl.child_by_field_name("name") {
                    get_node_text(sub, source).trim().to_string()
                } else {
                    get_node_text(decl, source).trim().to_string()
                };
                return if name.is_empty() { None } else { Some(name) };
            }
            _ => {
                if require_function_declarator && !saw_func_decl {
                    return None;
                }
                let name = get_node_text(decl, source).trim().to_string();
                return if name.is_empty() { None } else { Some(name) };
            }
        }
    }

    None
}

fn normalize_signature(raw: &str) -> String {
    raw.lines()
        .map(|l| l.trim())
        .filter(|l| !l.is_empty())
        .collect::<Vec<_>>()
        .join(" ")
}

fn parse_function_declarations(
    node: Node,
    source: &[u8],
    file_path: &str,
    enclosing_type: Option<&str>,
    symbols: &mut Vec<SymbolRecord>,
) {
    let span_node = if let Some(parent) = node.parent() {
        if parent.kind() == "template_declaration" {
            parent
        } else {
            node
        }
    } else {
        node
    };

    let mut cursor = node.walk();
    let declarators: Vec<Node> = node
        .children_by_field_name("declarator", &mut cursor)
        .collect();
    if declarators.is_empty() {
        return;
    }

    let start_line = span_node.start_position().row + 1;
    let end_line = node.end_position().row + 1;
    let sig_raw = get_node_text(span_node, source)
        .trim()
        .trim_end_matches(';')
        .trim();
    let sig = normalize_signature(sig_raw);
    let doc = extract_doc_from_previous_sibling(node, source);

    for decl in declarators {
        let Some(fn_name) = extract_declared_function_name(Some(decl), source, true) else {
            continue;
        };

        let (full_symbol_name, symbol_type) = if let Some(enc) = enclosing_type {
            if fn_name.contains("::") {
                (fn_name, "method".to_string())
            } else {
                (format!("{}::{}", enc, fn_name), "method".to_string())
            }
        } else if fn_name.contains("::") {
            (fn_name, "method".to_string())
        } else {
            (fn_name, "function".to_string())
        };

        symbols.push(SymbolRecord {
            file: file_path.to_string(),
            symbol_name: full_symbol_name,
            symbol_type,
            line_range: [start_line, end_line],
            signature: sig.clone(),
            docstring: doc.clone(),
            callees: vec![],
            cyclomatic_complexity: 1,
        });
    }
}

fn parse_function(
    node: Node,
    source: &[u8],
    file_path: &str,
    enclosing_type: Option<&str>,
) -> Option<SymbolRecord> {
    let fn_name = extract_declared_function_name(node.child_by_field_name("declarator"), source, false)?;

    let (full_symbol_name, symbol_type) = if let Some(enc) = enclosing_type {
        if fn_name.contains("::") {
            (fn_name, "method".to_string())
        } else {
            (format!("{}::{}", enc, fn_name), "method".to_string())
        }
    } else if fn_name.contains("::") {
        (fn_name, "method".to_string())
    } else {
        (fn_name, "function".to_string())
    };

    let span_node = if let Some(parent) = node.parent() {
        if parent.kind() == "template_declaration" {
            parent
        } else {
            node
        }
    } else {
        node
    };

    let start_line = span_node.start_position().row + 1;
    let end_line = node.end_position().row + 1;

    let body = node.child_by_field_name("body");
    let (callees, complexity) = if let Some(b) = body {
        analyze_cpp_body(b, source)
    } else {
        (vec![], 1)
    };

    let sig_raw = if let Some(b) = body {
        let start = span_node.start_byte();
        let end = b.start_byte();
        if end >= start && end <= source.len() {
            std::str::from_utf8(&source[start..end]).unwrap_or("").trim()
        } else {
            get_node_text(span_node, source).trim()
        }
    } else {
        get_node_text(span_node, source)
            .trim()
            .trim_end_matches(';')
            .trim()
    };
    let sig = normalize_signature(sig_raw);

    let doc = extract_doc_from_previous_sibling(node, source);

    Some(SymbolRecord {
        file: file_path.to_string(),
        symbol_name: full_symbol_name,
        symbol_type,
        line_range: [start_line, end_line],
        signature: sig,
        docstring: doc,
        callees,
        cyclomatic_complexity: complexity,
    })
}

fn extract_typedef_declarator_name(typedef_node: Node, source: &[u8]) -> Option<String> {
    let mut cursor = typedef_node.walk();
    let mut fallback: Option<String> = None;
    for decl in typedef_node.children_by_field_name("declarator", &mut cursor) {
        if decl.kind() == "type_identifier" || decl.kind() == "identifier" {
            let text = get_node_text(decl, source).trim();
            if !text.is_empty() {
                return Some(text.to_string());
            }
        }
        if fallback.is_none() {
            let mut cur = Some(decl);
            while let Some(n) = cur {
                if n.kind() == "type_identifier" || n.kind() == "identifier" {
                    let text = get_node_text(n, source).trim();
                    if !text.is_empty() {
                        fallback = Some(text.to_string());
                    }
                    break;
                }
                cur = n
                    .child_by_field_name("declarator")
                    .or_else(|| n.named_child(0));
            }
        }
    }
    fallback
}

fn parse_type(
    node: Node,
    source: &[u8],
    file_path: &str,
    enclosing_type: Option<&str>,
) -> Option<SymbolRecord> {
    // Only index type definitions that have a body (field_declaration_list or enumerator_list)
    let body = node.child_by_field_name("body")?;

    let mut from_typedef = false;
    let mut raw_name = node
        .child_by_field_name("name")
        .map(|n| get_node_text(n, source).trim().to_string())
        .unwrap_or_default();

    if raw_name.is_empty() {
        if let Some(parent) = node.parent() {
            if parent.kind() == "type_definition" {
                if let Some(td_name) = extract_typedef_declarator_name(parent, source) {
                    raw_name = td_name;
                    from_typedef = true;
                }
            }
        }
    }

    if raw_name.is_empty() {
        return None;
    }

    let full_name = if let Some(enc) = enclosing_type {
        if raw_name.contains("::") {
            raw_name.clone()
        } else {
            format!("{}::{}", enc, raw_name)
        }
    } else {
        raw_name.clone()
    };

    let span_node = if from_typedef {
        node.parent().unwrap_or(node)
    } else if let Some(parent) = node.parent() {
        if parent.kind() == "template_declaration" {
            parent
        } else {
            node
        }
    } else {
        node
    };

    let start_line = span_node.start_position().row + 1;
    let end_line = span_node.end_position().row + 1;

    let kind_str = match node.kind() {
        "class_specifier" => "class",
        "struct_specifier" => "struct",
        "enum_specifier" => "enum",
        "union_specifier" => "union",
        _ => "type",
    };

    let sig = if from_typedef {
        format!("typedef {} {}", kind_str, raw_name)
    } else {
        let start = span_node.start_byte();
        let end = body.start_byte();
        let sig_raw = if end >= start && end <= source.len() {
            std::str::from_utf8(&source[start..end]).unwrap_or("").trim()
        } else {
            get_node_text(span_node, source).trim()
        };
        normalize_signature(sig_raw)
    };

    let doc = extract_doc_from_previous_sibling(node, source);

    Some(SymbolRecord {
        file: file_path.to_string(),
        symbol_name: full_name,
        symbol_type: kind_str.to_string(),
        line_range: [start_line, end_line],
        signature: sig,
        docstring: doc,
        callees: vec![],
        cyclomatic_complexity: 1,
    })
}

fn analyze_cpp_body(body_node: Node, source: &[u8]) -> (Vec<String>, usize) {
    let mut complexity = 1usize;
    let mut callees = BTreeSet::new();

    let mut stack = vec![body_node];
    while let Some(current) = stack.pop() {
        let kind = current.kind();
        match kind {
            "if_statement"
            | "while_statement"
            | "do_statement"
            | "for_statement"
            | "for_range_loop"
            | "case_statement"
            | "catch_clause"
            | "conditional_expression" => {
                complexity += 1;
            }
            "binary_expression" => {
                if let Some(op) = current.child_by_field_name("operator") {
                    let op_text = get_node_text(op, source);
                    if op_text == "&&" || op_text == "||" {
                        complexity += 1;
                    }
                }
            }
            "call_expression" => {
                if let Some(func) = current.child_by_field_name("function") {
                    let name = match func.kind() {
                        "field_expression" => func
                            .child_by_field_name("field")
                            .map(|f| get_node_text(f, source).trim())
                            .unwrap_or(""),
                        "qualified_identifier" | "identifier" | "template_function" => {
                            let raw = get_node_text(func, source).trim();
                            raw.split('<').next().unwrap_or(raw).trim()
                        }
                        _ => "",
                    };
                    if !name.is_empty() && !is_cpp_keyword(name) {
                        callees.insert(name.to_string());
                    }
                }
            }
            _ => {}
        }

        let mut cursor = current.walk();
        for child in current.children(&mut cursor) {
            stack.push(child);
        }
    }

    (callees.into_iter().collect(), complexity.min(50))
}

fn is_cpp_keyword(name: &str) -> bool {
    matches!(
        name,
        "if" | "while"
            | "for"
            | "switch"
            | "catch"
            | "return"
            | "sizeof"
            | "typeof"
            | "alignof"
            | "decltype"
            | "static_cast"
            | "dynamic_cast"
            | "reinterpret_cast"
            | "const_cast"
            | "printf"
            | "fprintf"
            | "free"
            | "malloc"
            | "realloc"
            | "cout"
            | "cin"
            | "cerr"
            | "endl"
    )
}
