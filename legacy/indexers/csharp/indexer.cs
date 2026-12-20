#:package Microsoft.CodeAnalysis.CSharp@5.9.0
#:property PublishAot=false

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

Console.OutputEncoding = Encoding.UTF8;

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
        "bin", "obj", "node_modules", "target", "dist", "build", "vendor", "venv", "__pycache__"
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
            if (name.Equals("packages", StringComparison.OrdinalIgnoreCase) &&
                File.Exists(Path.Combine(dir, "packages.config")))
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

    // Index Constructors
    foreach (var ctor in root.DescendantNodes().OfType<ConstructorDeclarationSyntax>())
    {
        var span = ctor.GetLocation().GetLineSpan();
        var startLine = span.StartLinePosition.Line + 1;
        var endLine = span.EndLinePosition.Line + 1;

        var parentClass = ctor.Ancestors().OfType<BaseTypeDeclarationSyntax>().FirstOrDefault();
        var symbolName = parentClass != null ? $"{parentClass.Identifier.Text}.{ctor.Identifier.Text}" : ctor.Identifier.Text;

        var modifiers = string.Join(" ", ctor.Modifiers.Select(m => m.Text));
        var parameters = ctor.ParameterList.ToString();
        var sig = $"{modifiers} {symbolName}{parameters}".Trim();

        var callees = ctor.DescendantNodes()
            .OfType<InvocationExpressionSyntax>()
            .Select(inv => ExtractCallTarget(inv.Expression))
            .Where(name => !string.IsNullOrEmpty(name))
            .Distinct()
            .OrderBy(n => n)
            .ToList();

        int complexity = CalculateComplexity(ctor);

        symbols.Add(new SymbolRecord
        {
            File = normPath,
            SymbolName = symbolName,
            SymbolType = "constructor",
            LineRange = new[] { startLine, endLine },
            Signature = sig,
            Docstring = ExtractXmlDoc(ctor),
            Callees = callees,
            CyclomaticComplexity = complexity
        });
    }

    // Index Properties
    foreach (var prop in root.DescendantNodes().OfType<PropertyDeclarationSyntax>())
    {
        var span = prop.GetLocation().GetLineSpan();
        var startLine = span.StartLinePosition.Line + 1;
        var endLine = span.EndLinePosition.Line + 1;

        var parentClass = prop.Ancestors().OfType<BaseTypeDeclarationSyntax>().FirstOrDefault();
        var symbolName = parentClass != null ? $"{parentClass.Identifier.Text}.{prop.Identifier.Text}" : prop.Identifier.Text;

        var modifiers = string.Join(" ", prop.Modifiers.Select(m => m.Text));
        var propType = prop.Type.ToString();
        var sig = $"{modifiers} {propType} {symbolName}".Trim();

        var callees = prop.DescendantNodes()
            .OfType<InvocationExpressionSyntax>()
            .Select(inv => ExtractCallTarget(inv.Expression))
            .Where(name => !string.IsNullOrEmpty(name))
            .Distinct()
            .OrderBy(n => n)
            .ToList();

        int complexity = CalculateComplexity(prop);

        symbols.Add(new SymbolRecord
        {
            File = normPath,
            SymbolName = symbolName,
            SymbolType = "property",
            LineRange = new[] { startLine, endLine },
            Signature = sig,
            Docstring = ExtractXmlDoc(prop),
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
            case DoStatementSyntax:
            case ForStatementSyntax:
            case ForEachStatementSyntax:
            case CatchClauseSyntax:
            case CaseSwitchLabelSyntax:
            case CasePatternSwitchLabelSyntax:
            case SwitchExpressionArmSyntax:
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

    var rawLines = trivia.ToString().Replace("\r\n", "\n").Replace("\r", "\n").Split('\n');
    var cleaned = new List<string>();
    foreach (var rawLine in rawLines)
    {
        var line = Regex.Replace(rawLine, @"^\s*///\s?", "");
        line = Regex.Replace(line, @"^\s*/\*\*+\s?", "");
        line = Regex.Replace(line, @"\s*\*+/\s*$", "");
        line = Regex.Replace(line, @"^\s*\*(?!/)\s?", "");
        line = Regex.Replace(line, @"</?summary\s*>", "", RegexOptions.IgnoreCase).Trim();
        if (!string.IsNullOrEmpty(line))
        {
            cleaned.Add(line);
        }
    }

    var joined = string.Join(" ", cleaned).Trim();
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
