use quote::ToTokens;
use serde::Serialize;
use std::collections::BTreeSet;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use syn::spanned::Spanned;
use syn::visit::Visit;
use syn::{
    Attribute, Expr, ExprBinary, ExprCall, ExprForLoop, ExprIf, ExprLoop, ExprMatch,
    ExprMethodCall, ExprWhile, File, ImplItem, Item, ItemEnum, ItemFn, ItemImpl, ItemMod,
    ItemStruct, ItemTrait, ItemType, Meta, TraitItem,
};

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
        collect_rust_files(Path::new(&d), &mut target_files);
    }

    let mut all_symbols: Vec<SymbolRecord> = Vec::new();
    for f in target_files {
        match index_rust_file(&f) {
            Ok(mut syms) => all_symbols.append(&mut syms),
            Err(e) => eprintln!("Warning: failed to index {:?}: {}", f, e),
        }
    }

    let stdout = std::io::stdout();
    let _ = serde_json::to_writer_pretty(stdout.lock(), &all_symbols);
    println!();
}

fn collect_rust_files(dir: &Path, out: &mut Vec<PathBuf>) {
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
                if name.starts_with('.') || name == "target" || name == "vendor" || name == "node_modules" || name == "bin" || name == "obj" || name == "dist" || name == "build" || name == "venv" {
                    continue;
                }
                collect_rust_files(&p, out);
            } else if p.is_file() {
                if let Some(ext) = p.extension() {
                    if ext == "rs" {
                        out.push(p);
                    }
                }
            }
        }
    }
}

fn extract_doc_comment(attrs: &[Attribute]) -> Option<String> {
    let mut docs = Vec::new();
    for attr in attrs {
        if attr.path().is_ident("doc") {
            if let Meta::NameValue(meta) = &attr.meta {
                if let Expr::Lit(expr_lit) = &meta.value {
                    if let syn::Lit::Str(s) = &expr_lit.lit {
                        docs.push(s.value().trim().to_string());
                    }
                }
            }
        }
    }
    if docs.is_empty() {
        None
    } else {
        Some(docs.join("\n"))
    }
}

struct BodyAnalyzer {
    complexity: usize,
    callees: BTreeSet<String>,
}

impl BodyAnalyzer {
    fn new() -> Self {
        Self {
            complexity: 1,
            callees: BTreeSet::new(),
        }
    }
}

impl<'ast> Visit<'ast> for BodyAnalyzer {
    fn visit_expr_if(&mut self, i: &'ast ExprIf) {
        self.complexity += 1;
        syn::visit::visit_expr_if(self, i);
    }

    fn visit_expr_while(&mut self, i: &'ast ExprWhile) {
        self.complexity += 1;
        syn::visit::visit_expr_while(self, i);
    }

    fn visit_expr_loop(&mut self, i: &'ast ExprLoop) {
        self.complexity += 1;
        syn::visit::visit_expr_loop(self, i);
    }

    fn visit_expr_for_loop(&mut self, i: &'ast ExprForLoop) {
        self.complexity += 1;
        syn::visit::visit_expr_for_loop(self, i);
    }

    fn visit_expr_match(&mut self, i: &'ast ExprMatch) {
        if i.arms.len() > 1 {
            self.complexity += i.arms.len() - 1;
        }
        for arm in &i.arms {
            if arm.guard.is_some() {
                self.complexity += 1;
            }
        }
        syn::visit::visit_expr_match(self, i);
    }

    fn visit_expr_binary(&mut self, i: &'ast ExprBinary) {
        match i.op {
            syn::BinOp::And(_) | syn::BinOp::Or(_) => {
                self.complexity += 1;
            }
            _ => {}
        }
        syn::visit::visit_expr_binary(self, i);
    }

    fn visit_expr_call(&mut self, i: &'ast ExprCall) {
        if let Expr::Path(path) = &*i.func {
            if let Some(seg) = path.path.segments.last() {
                let name = seg.ident.to_string();
                if !is_rust_keyword(&name) {
                    self.callees.insert(name);
                }
            }
        }
        syn::visit::visit_expr_call(self, i);
    }

    fn visit_expr_method_call(&mut self, i: &'ast ExprMethodCall) {
        let name = i.method.to_string();
        if !is_rust_keyword(&name) {
            self.callees.insert(name);
        }
        syn::visit::visit_expr_method_call(self, i);
    }
}

fn is_rust_keyword(name: &str) -> bool {
    matches!(
        name,
        "println"
            | "print"
            | "eprintln"
            | "format"
            | "panic"
            | "vec"
            | "assert"
            | "assert_eq"
            | "unreachable"
            | "todo"
            | "clone"
            | "to_string"
            | "into"
            | "from"
            | "unwrap"
            | "expect"
            | "as_ref"
            | "len"
            | "is_empty"
    )
}

fn qualify_name(scope: Option<&str>, name: &str) -> String {
    match scope {
        Some(prefix) if !prefix.is_empty() => format!("{}::{}", prefix, name),
        _ => name.to_string(),
    }
}

fn collect_items(
    items: &[Item],
    norm_path: &str,
    scope: Option<&str>,
    symbols: &mut Vec<SymbolRecord>,
) {
    for item in items {
        match item {
            Item::Struct(ItemStruct { ident, attrs, vis, .. }) => {
                let span = ident.span();
                let start_line = span.start().line;
                let end_line = item.span().end().line;
                let vis_str = vis.to_token_stream().to_string();
                let sig = format!(
                    "{}struct {}",
                    if vis_str.is_empty() {
                        "".to_string()
                    } else {
                        format!("{} ", vis_str)
                    },
                    ident
                );
                symbols.push(SymbolRecord {
                    file: norm_path.to_string(),
                    symbol_name: qualify_name(scope, &ident.to_string()),
                    symbol_type: "struct".to_string(),
                    line_range: [start_line, end_line],
                    signature: sig,
                    docstring: extract_doc_comment(attrs),
                    callees: vec![],
                    cyclomatic_complexity: 1,
                });
            }
            Item::Enum(ItemEnum { ident, attrs, vis, .. }) => {
                let start_line = ident.span().start().line;
                let end_line = item.span().end().line;
                let vis_str = vis.to_token_stream().to_string();
                let sig = format!(
                    "{}enum {}",
                    if vis_str.is_empty() {
                        "".to_string()
                    } else {
                        format!("{} ", vis_str)
                    },
                    ident
                );
                symbols.push(SymbolRecord {
                    file: norm_path.to_string(),
                    symbol_name: qualify_name(scope, &ident.to_string()),
                    symbol_type: "enum".to_string(),
                    line_range: [start_line, end_line],
                    signature: sig,
                    docstring: extract_doc_comment(attrs),
                    callees: vec![],
                    cyclomatic_complexity: 1,
                });
            }
            Item::Trait(ItemTrait {
                ident,
                attrs,
                vis,
                items: trait_items,
                ..
            }) => {
                let start_line = ident.span().start().line;
                let end_line = item.span().end().line;
                let vis_str = vis.to_token_stream().to_string();
                let sig = format!(
                    "{}trait {}",
                    if vis_str.is_empty() {
                        "".to_string()
                    } else {
                        format!("{} ", vis_str)
                    },
                    ident
                );
                let trait_name = qualify_name(scope, &ident.to_string());
                symbols.push(SymbolRecord {
                    file: norm_path.to_string(),
                    symbol_name: trait_name.clone(),
                    symbol_type: "trait".to_string(),
                    line_range: [start_line, end_line],
                    signature: sig,
                    docstring: extract_doc_comment(attrs),
                    callees: vec![],
                    cyclomatic_complexity: 1,
                });

                for trait_item in trait_items {
                    if let TraitItem::Fn(method) = trait_item {
                        let m_start = method.sig.ident.span().start().line;
                        let m_end = method.span().end().line;
                        let (callees, complexity) = if let Some(block) = &method.default {
                            let mut analyzer = BodyAnalyzer::new();
                            analyzer.visit_block(block);
                            (analyzer.callees.into_iter().collect(), analyzer.complexity)
                        } else {
                            (vec![], 1)
                        };
                        let method_name = format!("{}::{}", trait_name, method.sig.ident);
                        symbols.push(SymbolRecord {
                            file: norm_path.to_string(),
                            symbol_name: method_name,
                            symbol_type: "method".to_string(),
                            line_range: [m_start, m_end],
                            signature: method.sig.to_token_stream().to_string(),
                            docstring: extract_doc_comment(&method.attrs),
                            callees,
                            cyclomatic_complexity: complexity,
                        });
                    }
                }
            }
            Item::Fn(ItemFn { sig, attrs, block, .. }) => {
                let start_line = sig.ident.span().start().line;
                let end_line = block.span().end().line;
                let mut analyzer = BodyAnalyzer::new();
                analyzer.visit_block(block);

                symbols.push(SymbolRecord {
                    file: norm_path.to_string(),
                    symbol_name: qualify_name(scope, &sig.ident.to_string()),
                    symbol_type: "function".to_string(),
                    line_range: [start_line, end_line],
                    signature: sig.to_token_stream().to_string(),
                    docstring: extract_doc_comment(attrs),
                    callees: analyzer.callees.into_iter().collect(),
                    cyclomatic_complexity: analyzer.complexity,
                });
            }
            Item::Impl(ItemImpl { self_ty, items: impl_items, .. }) => {
                let raw_type_name = self_ty.to_token_stream().to_string().replace(' ', "");
                let type_name = if raw_type_name.contains("::") {
                    raw_type_name
                } else {
                    qualify_name(scope, &raw_type_name)
                };
                for impl_item in impl_items {
                    if let ImplItem::Fn(method) = impl_item {
                        let start_line = method.sig.ident.span().start().line;
                        let end_line = method.block.span().end().line;
                        let mut analyzer = BodyAnalyzer::new();
                        analyzer.visit_block(&method.block);

                        let method_name = format!("{}::{}", type_name, method.sig.ident);
                        symbols.push(SymbolRecord {
                            file: norm_path.to_string(),
                            symbol_name: method_name,
                            symbol_type: "method".to_string(),
                            line_range: [start_line, end_line],
                            signature: method.sig.to_token_stream().to_string(),
                            docstring: extract_doc_comment(&method.attrs),
                            callees: analyzer.callees.into_iter().collect(),
                            cyclomatic_complexity: analyzer.complexity,
                        });
                    }
                }
            }
            Item::Type(ItemType { ident, attrs, vis, .. }) => {
                let start_line = ident.span().start().line;
                let end_line = item.span().end().line;
                let vis_str = vis.to_token_stream().to_string();
                let sig = format!(
                    "{}type {}",
                    if vis_str.is_empty() {
                        "".to_string()
                    } else {
                        format!("{} ", vis_str)
                    },
                    ident
                );
                symbols.push(SymbolRecord {
                    file: norm_path.to_string(),
                    symbol_name: qualify_name(scope, &ident.to_string()),
                    symbol_type: "type".to_string(),
                    line_range: [start_line, end_line],
                    signature: sig,
                    docstring: extract_doc_comment(attrs),
                    callees: vec![],
                    cyclomatic_complexity: 1,
                });
            }
            Item::Mod(ItemMod {
                ident,
                attrs,
                vis,
                content,
                ..
            }) => {
                if let Some((_, mod_items)) = content {
                    let start_line = ident.span().start().line;
                    let end_line = item.span().end().line;
                    let vis_str = vis.to_token_stream().to_string();
                    let sig = format!(
                        "{}mod {}",
                        if vis_str.is_empty() {
                            "".to_string()
                        } else {
                            format!("{} ", vis_str)
                        },
                        ident
                    );
                    let mod_name = qualify_name(scope, &ident.to_string());
                    symbols.push(SymbolRecord {
                        file: norm_path.to_string(),
                        symbol_name: mod_name.clone(),
                        symbol_type: "module".to_string(),
                        line_range: [start_line, end_line],
                        signature: sig,
                        docstring: extract_doc_comment(attrs),
                        callees: vec![],
                        cyclomatic_complexity: 1,
                    });
                    collect_items(mod_items, norm_path, Some(&mod_name), symbols);
                }
            }
            _ => {}
        }
    }
}

fn index_rust_file(path: &Path) -> Result<Vec<SymbolRecord>, Box<dyn std::error::Error>> {
    let content = fs::read_to_string(path)?;
    let syntax_file: File = syn::parse_file(&content)?;
    let norm_path = path.to_string_lossy().replace('\\', "/");

    let mut symbols = Vec::new();
    collect_items(&syntax_file.items, &norm_path, None, &mut symbols);

    Ok(symbols)
}
