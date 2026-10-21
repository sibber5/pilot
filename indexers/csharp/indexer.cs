#:package Microsoft.CodeAnalysis.CSharp@5.9.0
#:property PublishAot=false

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

string? filePath = null;
string? dirPath = null;

for (int i = 0; i < args.Length; i++)
{
    if (args[i] == "--file" && i + 1 < args.Length)
    {
        filePath = args[++i];
    }
    else if (args[i] == "--dir" && i + 1 < args.Length)
    {
        dirPath = args[++i];
    }
    else if (!args[i].StartsWith("--"))
    {
        if (Directory.Exists(args[i]))
            dirPath = args[i];
        else
            filePath = args[i];
    }
}

var files = new List<string>();
if (!string.IsNullOrEmpty(filePath) && File.Exists(filePath))
{
    files.Add(filePath);
}
else if (!string.IsNullOrEmpty(dirPath) && Directory.Exists(dirPath))
{
    var ignoredDirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
    {
        "bin", "obj", "node_modules", "target", "dist", "build", "vendor", "packages", "venv", "__pycache__"
    };
    void CollectCsFiles(string dir)
    {
        foreach (var f in Directory.GetFiles(dir, "*.cs"))
        {
            if (!f.EndsWith(".g.cs", StringComparison.OrdinalIgnoreCase))
                files.Add(f);
        }
        foreach (var sub in Directory.GetDirectories(dir))
        {
            var name = Path.GetFileName(sub);
            if (name.StartsWith(".") || ignoredDirs.Contains(name))
                continue;
            CollectCsFiles(sub);
        }
    }
    CollectCsFiles(dirPath);
}

var allSymbols = new List<SymbolRecord>();
foreach (var file in files)
{
    try
    {
        allSymbols.AddRange(IndexCSharpFile(file));
    }
    catch (Exception ex)
    {
        Console.Error.WriteLine($"Warning: failed to index {file}: {ex.Message}");
    }
}

var options = new JsonSerializerOptions
{
    WriteIndented = true,
    Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    TypeInfoResolver = new System.Text.Json.Serialization.Metadata.DefaultJsonTypeInfoResolver()
};

Console.WriteLine(JsonSerializer.Serialize(allSymbols, options));

List<SymbolRecord> IndexCSharpFile(string path)
{
    var text = File.ReadAllText(path);
    var tree = CSharpSyntaxTree.ParseText(text, path: path);
    var root = tree.GetCompilationUnitRoot();
    var normPath = path.Replace('\\', '/');

    var symbols = new List<SymbolRecord>();

    // Index Types: Classes, Structs, Interfaces, Records, Enums
    foreach (var typeDecl in root.DescendantNodes().OfType<BaseTypeDeclarationSyntax>())
    {
        var span = typeDecl.GetLocation().GetLineSpan();
        var startLine = span.StartLinePosition.Line + 1;
        var endLine = span.EndLinePosition.Line + 1;

        string kind = typeDecl switch
        {
            ClassDeclarationSyntax => "class",
            InterfaceDeclarationSyntax => "interface",
            StructDeclarationSyntax => "struct",
            RecordDeclarationSyntax => "record",
            EnumDeclarationSyntax => "enum",
            _ => "type"
        };

        var modifiers = string.Join(" ", typeDecl.Modifiers.Select(m => m.Text));
        var sig = $"{modifiers} {kind} {typeDecl.Identifier.Text}".Trim();
        var doc = ExtractXmlDoc(typeDecl);

        symbols.Add(new SymbolRecord
        {
            File = normPath,
            SymbolName = typeDecl.Identifier.Text,
            SymbolType = kind,
            LineRange = new[] { startLine, endLine },
            Signature = sig,
            Docstring = doc,
            Callees = new List<string>(),
            CyclomaticComplexity = 1
        });
    }

    // Index Methods and Constructors
    foreach (var method in root.DescendantNodes().OfType<MethodDeclarationSyntax>())
    {
        var span = method.GetLocation().GetLineSpan();
        var startLine = span.StartLinePosition.Line + 1;
        var endLine = span.EndLinePosition.Line + 1;

        var parentClass = method.Ancestors().OfType<BaseTypeDeclarationSyntax>().FirstOrDefault();
        var symbolName = parentClass != null ? $"{parentClass.Identifier.Text}.{method.Identifier.Text}" : method.Identifier.Text;

        var modifiers = string.Join(" ", method.Modifiers.Select(m => m.Text));
        var returnType = method.ReturnType.ToString();
        var parameters = method.ParameterList.ToString();
        var sig = $"{modifiers} {returnType} {symbolName}{parameters}".Trim();

        var callees = method.DescendantNodes()
            .OfType<InvocationExpressionSyntax>()
            .Select(inv => ExtractCallTarget(inv.Expression))
            .Where(name => !string.IsNullOrEmpty(name))
            .Distinct()
            .OrderBy(n => n)
            .ToList();

        int complexity = CalculateComplexity(method);

        symbols.Add(new SymbolRecord
        {
            File = normPath,
            SymbolName = symbolName,
            SymbolType = "method",
            LineRange = new[] { startLine, endLine },
            Signature = sig,
            Docstring = ExtractXmlDoc(method),
            Callees = callees,
            CyclomaticComplexity = complexity
        });
    }

    return symbols;
}

string ExtractCallTarget(ExpressionSyntax expr)
{
    return expr switch
    {
        MemberAccessExpressionSyntax ma => ma.Name.Identifier.Text,
        IdentifierNameSyntax id => id.Identifier.Text,
        _ => ""
    };
}

int CalculateComplexity(SyntaxNode node)
{
    int complexity = 1;
    foreach (var desc in node.DescendantNodes())
    {
        switch (desc)
        {
            case IfStatementSyntax:
            case WhileStatementSyntax:
            case ForStatementSyntax:
            case ForEachStatementSyntax:
            case CaseSwitchLabelSyntax:
            case ConditionalExpressionSyntax:
                complexity++;
                break;
            case BinaryExpressionSyntax bin when bin.IsKind(SyntaxKind.LogicalAndExpression) || bin.IsKind(SyntaxKind.LogicalOrExpression):
                complexity++;
                break;
            case BinaryExpressionSyntax bin when bin.IsKind(SyntaxKind.CoalesceExpression):
                complexity++;
                break;
        }
    }
    return complexity;
}

string? ExtractXmlDoc(SyntaxNode node)
{
    var trivia = node.GetLeadingTrivia()
        .Select(t => t.GetStructure())
        .OfType<DocumentationCommentTriviaSyntax>()
        .FirstOrDefault();

    if (trivia == null) return null;

    var text = trivia.ToString()
        .Replace("///", "")
        .Replace("/**", "")
        .Replace("*/", "")
        .Replace("*", "")
        .Trim();

    var lines = text.Split('\n', StringSplitOptions.RemoveEmptyEntries)
        .Select(l => l.Trim())
        .Where(l => !string.IsNullOrEmpty(l) && !l.StartsWith("<summary>") && !l.StartsWith("</summary>"));

    var joined = string.Join(" ", lines).Trim();
    return string.IsNullOrEmpty(joined) ? null : joined;
}

public class SymbolRecord
{
    [JsonPropertyName("file")]
    public string File { get; set; } = "";

    [JsonPropertyName("symbol_name")]
    public string SymbolName { get; set; } = "";

    [JsonPropertyName("symbol_type")]
    public string SymbolType { get; set; } = "";

    [JsonPropertyName("line_range")]
    public int[] LineRange { get; set; } = new int[2];

    [JsonPropertyName("signature")]
    public string Signature { get; set; } = "";

    [JsonPropertyName("docstring")]
    public string? Docstring { get; set; }

    [JsonPropertyName("callees")]
    public List<string> Callees { get; set; } = new();

    [JsonPropertyName("cyclomatic_complexity")]
    public int CyclomaticComplexity { get; set; } = 1;
}
