unit uASTProcessor;

interface

uses
  System.SysUtils,
  System.Classes,
  System.Generics.Collections,
  System.RegularExpressions,
  DelphiAST,
  DelphiAST.Context, DelphiAST.Source, System.JSON,
  DelphiAST.Classes,
  DelphiAST.Consts,
  DelphiAST.SimpleParserEx,
  DelphiAST.Writer,
  SimpleParser.Lexer.Types,
  uFolderScanner;

type
  TCodeChunkType = (
    ctClass,
    ctInterface,
    ctRecord,
    ctProcedure,
    ctFunction,
    ctConstructor,
    ctDestructor,
    ctProperty,
    ctType,
    ctConst,
    ctVar,
    ctMethodImplementation,
    ctUnit,
    ctResourceString,
    ctReference,
    ctFile,
    ctProgram,
    ctLibrary,
    ctPackage
  );

  TCodeChunk = class
  private
    FChunkGUID: string;           // Unique GUID for this chunk (for embedding matching)
    FChunkType: TCodeChunkType;
    FName: string;
    FFullName: string;
    FContent: string;
    FEnrichedText: string;        // Code + metadata for embedding
    FSpanishTerms: string;        // JSON array of detected Spanish terms
    FDomainTags: string;          // CSV domain tags for filtering
    FFileName: string;
    FStartLine: Integer;
    FEndLine: Integer;
    FSourceSpansJSON, FSelectionSpanJSON, FOwnerFileName, FScopeGraphJSON: string;
    FComments: string;
    FParentClass: string;
    FImplementedInterfaces: TStringList;
    FVisibility: string;
    FMethodSignature: string; // To store full method signature for matching
    FIsDeclaration: Boolean;   // True if this chunk represents a declaration, False for implementation
  public
    constructor Create;
    destructor Destroy; override;

    property ChunkGUID: string read FChunkGUID write FChunkGUID;
    property ChunkType: TCodeChunkType read FChunkType write FChunkType;
    property Name: string read FName write FName;
    property FullName: string read FFullName write FFullName;
    property Content: string read FContent write FContent;
    property EnrichedText: string read FEnrichedText write FEnrichedText;
    property SpanishTerms: string read FSpanishTerms write FSpanishTerms;
    property DomainTags: string read FDomainTags write FDomainTags;
    property FileName: string read FFileName write FFileName;
    property StartLine: Integer read FStartLine write FStartLine;
    property EndLine: Integer read FEndLine write FEndLine;
    property ScopeGraphJSON: string read FScopeGraphJSON write FScopeGraphJSON;
    property OwnerFileName: string read FOwnerFileName write FOwnerFileName;
    property SourceSpansJSON: string read FSourceSpansJSON write FSourceSpansJSON;
    property SelectionSpanJSON: string read FSelectionSpanJSON write FSelectionSpanJSON;
    property Comments: string read FComments write FComments;
    property ParentClass: string read FParentClass write FParentClass;
    property ImplementedInterfaces: TStringList read FImplementedInterfaces;
    property Visibility: string read FVisibility write FVisibility;
    property MethodSignature: string read FMethodSignature write FMethodSignature;
    property IsDeclaration: Boolean read FIsDeclaration write FIsDeclaration;
  end;

  TCodeChunkList = class(TObjectList<TCodeChunk>)
  public
    procedure MoveTo(ADestination: TCodeChunkList);
    procedure RetainUnparsedFile(AParsedFile: TParsedFile);
    function FindByName(const AName: string): TCodeChunk;
    function GetByType(AType: TCodeChunkType): TList<TCodeChunk>;
  end;

  TIncludeHandler = class(TInterfacedObject, IIncludeHandler)
  private
    FRootFile: string;
    FSources: TObjectDictionary<string, TStringList>;
    FContext: TPasParserContext;
    FSnapshots: TDictionary<string,string>;
    FRecoveryIncludes: TDictionary<string,Boolean>;
  public
    constructor Create(const ARootFile: string; ASources: TObjectDictionary<string, TStringList>;
      AContext: TPasParserContext = nil; ASnapshots: TDictionary<string,string> = nil;
      AUseDefines: Boolean = True);
    destructor Destroy; override;
    function GetIncludeFileContent(const ParentFileName, IncludeName: string;
      out Content: string; out FileName: string): Boolean;
  end;

  TCurrentSection = (csInterface, csImplementation);

  TASTProcessor = class
  private
    FSourceLines: TStringList;
    FSourceTexts: TDictionary<string,string>;
    FLastParseError: string;
    FSourceFileName: string;
    FIncludedSources: TObjectDictionary<string, TStringList>;
    FLastParseMode: string;
    FLastFullParseError: string;
    FLastParseAttempts: Integer;
    FLastAttemptErrors: TList<string>;
    FCollectDiagnostics: Boolean;
    FFragmentMode: Boolean;
    FNativeStatementFragment: Boolean;
    FContext: TPasParserContext;
    FCurrentSection: TCurrentSection;
    FMethodDeclarations: TDictionary<string, TCodeChunk>; // To store declarations for linking
    procedure ProcessNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
    procedure ProcessClassNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
    procedure ProcessInterfaceNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
    procedure ProcessMethodNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList; ChunkType: TCodeChunkType;
      AIsImplementation: Boolean = False);
    procedure ProcessTypeNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
    procedure ProcessConstNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
    procedure ProcessVarNode(Node: TSyntaxNode; const FileName, SourceCode: string;
      Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);

    procedure ApplyNodeSource(Chunk: TCodeChunk; Node: TSyntaxNode);
    function ExtractNodeContent(Node: TSyntaxNode; const SourceCode: string): string;
    function GetNodeName(Node: TSyntaxNode): string;
    function GetParentClassName(Node: TSyntaxNode): string;
    function GetImplementedInterfaces(Node: TSyntaxNode): TStringList;
    function GetVisibilityFromNode(Node: TSyntaxNode): string;
    function AssociateComments(Node: TSyntaxNode; Comments: TObjectList<TCommentNode>): string;

    function TryParseContent(const AContent, AFilePath: string; out AChunks: TCodeChunkList;
      AInterfaceOnly: Boolean = False; AUseDefines: Boolean = True;
      const AOriginalContent: string = ''; AWin32: Boolean = False;
      AFragmentKind: TPasFragmentKind = pfNone): Boolean;
    function TrySourceFragments(const AContent, AFilePath: string; out AChunks: TCodeChunkList): Boolean;
    function GetLastAttemptErrors: TArray<string>;

  public
    // Recovery diagnostics are opt-in; normal indexing retains no attempt history.
    constructor Create(AContext: TPasParserContext = nil; ACollectDiagnostics: Boolean = False);
    destructor Destroy; override;
    property LastParseError: string read FLastParseError;
    property LastParseMode: string read FLastParseMode;
    property LastFullParseError: string read FLastFullParseError;
    property LastParseAttempts: Integer read FLastParseAttempts;
    property LastAttemptErrors: TArray<string> read GetLastAttemptErrors;

    // Process a single file, returns chunks for that file
    function ProcessSingleFile(AParsedFile: TParsedFile): TCodeChunkList;

    // Process multiple files (legacy method, uses ProcessSingleFile internally)
    function ProcessFiles(AFiles: TStringList; AKeepUnparsedFiles: Boolean = False): TCodeChunkList;
  end;

implementation

uses
  uScopeGraph, uIndexContext, System.StrUtils,
  System.IOUtils,
  System.Math,
  System.TypInfo,
  System.Diagnostics;

{ TCodeChunk }

constructor TCodeChunk.Create;
begin
  inherited Create;
  FChunkGUID := GUIDToString(TGUID.NewGuid);  // Generate unique GUID for this chunk
  FImplementedInterfaces := TStringList.Create;
  FMethodSignature := '';
  FIsDeclaration := False;
end;

destructor TCodeChunk.Destroy;
begin
  FImplementedInterfaces.Free;
  inherited Destroy;
end;

{ TCodeChunkList }

procedure TCodeChunkList.RetainUnparsedFile(AParsedFile: TParsedFile);
var Chunk: TCodeChunk; Line, I: Integer;
begin
  if (Count <> 0) or not Assigned(AParsedFile) then Exit;
  Chunk := TCodeChunk.Create;
  try
    Chunk.ChunkType := ctFile;
    Chunk.Name := ChangeFileExt(ExtractFileName(AParsedFile.FilePath), '');
    Chunk.FullName := Chunk.Name;
    Chunk.FileName := AParsedFile.FilePath;
    Chunk.OwnerFileName := AParsedFile.FilePath;
    Chunk.Content := AParsedFile.Content;
    Chunk.Comments := 'Full-text source file; AST declarations were not extracted.';
    Chunk.StartLine := 1;
    Line := 1;
    for I := 1 to Length(AParsedFile.Content) do
      if (AParsedFile.Content[I] = #13) or
         ((AParsedFile.Content[I] = #10) and
          ((I = 1) or (AParsedFile.Content[I-1] <> #13))) then Inc(Line);
    Chunk.EndLine := Line;
    // This is searchable text, not a declaration or an invented AST range.
    Add(Chunk);
  except Chunk.Free; raise; end;
end;

procedure TCodeChunkList.MoveTo(ADestination: TCodeChunkList);
var RequiredCapacity, GrownCapacity: NativeInt;
begin
  if ADestination = nil then
    raise EArgumentNilException.Create('Chunk destination');
  if ADestination = Self then
    raise EArgumentException.Create('Cannot move chunks to the same list');
  if Count = 0 then Exit;
  RequiredCapacity := ADestination.Count + Count;
  if ADestination.Capacity < RequiredCapacity then
  begin
    GrownCapacity := ADestination.Capacity + ADestination.Capacity div 4;
    if GrownCapacity < RequiredCapacity then GrownCapacity := RequiredCapacity;
    ADestination.Capacity := GrownCapacity;
  end;
  // Removing the first item shifts the entire tail on every extraction.
  // Reverse once and extract from the end to preserve order in linear time.
  Reverse;
  while Count > 0 do
    ADestination.Add(ExtractAt(Count - 1));
end;

function TCodeChunkList.FindByName(const AName: string): TCodeChunk;
var
  Chunk: TCodeChunk;
begin
  Result := nil;
  for Chunk in Self do
  begin
    if SameText(Chunk.Name, AName) or SameText(Chunk.FullName, AName) then
    begin
      Result := Chunk;
      Break;
    end;
  end;
end;

function TCodeChunkList.GetByType(AType: TCodeChunkType): TList<TCodeChunk>;
var
  Chunk: TCodeChunk;
begin
  Result := TList<TCodeChunk>.Create;
  for Chunk in Self do
  begin
    if Chunk.ChunkType = AType then
      Result.Add(Chunk);
  end;
end;

{ TIncludeHandler }

constructor TIncludeHandler.Create(const ARootFile: string; ASources: TObjectDictionary<string, TStringList>;
  AContext: TPasParserContext; ASnapshots: TDictionary<string,string>; AUseDefines: Boolean);
begin
  inherited Create;
  FSnapshots := ASnapshots;
  FRootFile := ARootFile;
  FContext := AContext;
  FSources := ASources;
  if not AUseDefines then FRecoveryIncludes := TDictionary<string,Boolean>.Create;
end;

destructor TIncludeHandler.Destroy;
begin
  FRecoveryIncludes.Free;
  inherited;
end;

function TIncludeHandler.GetIncludeFileContent(const ParentFileName, IncludeName: string;
  out Content: string; out FileName: string): Boolean;
var Directories: TStringList;
begin
  Result := False; Content := ''; FileName := '';
  Directories := TStringList.Create;
  try
    var Parent := ParentFileName;
    if Parent = '' then Parent := FRootFile;
    var Directory := ExtractFilePath(Parent);
    Directories.Add(Directory);
    if Assigned(FContext) then
    begin
      for var Path in FContext.IncludePaths do Directories.Add(Path);
      for var Path in FContext.SearchPaths do Directories.Add(Path);
    end
    else
      for var Level := 0 to 4 do
      begin
        var Up := ExtractFilePath(ExcludeTrailingPathDelimiter(Directory));
        if SameText(Up, Directory) then Break;
        Directories.Add(Up); Directory := Up;
      end;
    for Directory in Directories do
    begin
      var Name := IncludeName.Replace('*', TPath.GetFileNameWithoutExtension(Parent));
      // An unsupported include spelling must produce a source diagnostic,
      // rather than an exception inside the Windows path helpers.
      if not TPath.HasValidPathChars(Name, False) then
        raise EIncludeError.Create('Invalid include filename: ' + IncludeName);
      if (Directory <> '') and not TPath.HasValidPathChars(Directory, False) then Continue;
      var Candidate := ExpandFileName(TPath.Combine(Directory, Name));
      if not Assigned(FContext) and not TFile.Exists(Candidate) and (TPath.GetExtension(Candidate) = '') then
      begin
        if TFile.Exists(Candidate + '.inc') then Candidate := Candidate + '.inc'
        else if TFile.Exists(Candidate + '.pas') then Candidate := Candidate + '.pas';
      end;
      if not TFile.Exists(Candidate) then Continue;
      // Disabling conditionals also disables include guards. Do not turn a
      // shared include DAG into exponentially duplicated declarations/graphs.
      // Reject this recovery attempt; normal guarded parsing remains unchanged.
      if Assigned(FRecoveryIncludes) then
      begin
        var IncludeKey := LowerCase(Candidate);
        if FRecoveryIncludes.ContainsKey(IncludeKey) then
          raise EIncludeError.Create('Repeated include while conditional guards are disabled');
        FRecoveryIncludes.Add(IncludeKey, True);
      end;
      var Lines: TStringList;
      if not Assigned(FSnapshots) or not FSnapshots.TryGetValue(Candidate,Content) then
      begin
        Content:=ReadSourceFile(Candidate);
        if Assigned(FSnapshots) then FSnapshots.AddOrSetValue(Candidate,Content);
      end;
      if not FSources.TryGetValue(Candidate, Lines) then
      begin
        Lines := TStringList.Create;
        try Lines.Text:=Content; FSources.Add(Candidate, Lines);
        except Lines.Free; raise; end;
      end;
      FileName := Candidate; Exit(True);
    end;
    raise EIncludeError.Create('Include file not found: ' + IncludeName);
  finally Directories.Free; end;
end;

{ TASTProcessor }

constructor TASTProcessor.Create(AContext: TPasParserContext; ACollectDiagnostics: Boolean);
begin
  inherited Create;
  FContext := AContext;
  FCollectDiagnostics := ACollectDiagnostics;
  FLastAttemptErrors := TList<string>.Create;
  FSourceTexts := TDictionary<string,string>.Create;
  FMethodDeclarations := TDictionary<string, TCodeChunk>.Create;
  FSourceLines := TStringList.Create;
  FIncludedSources := TObjectDictionary<string, TStringList>.Create([doOwnsValues]);
end;

destructor TASTProcessor.Destroy;
begin
  FLastAttemptErrors.Free;
  FSourceTexts.Free;
  FSourceLines.Free;
  FIncludedSources.Free;
  FMethodDeclarations.Free;
  inherited Destroy;
end;

function TASTProcessor.GetLastAttemptErrors: TArray<string>;
begin
  Result := FLastAttemptErrors.ToArray;
end;

function TASTProcessor.GetNodeName(Node: TSyntaxNode): string;
var
  NameNode: TSyntaxNode;
begin
  Result := '';
  
  // Look for name attribute first
  if Node.HasAttribute(anName) then
  begin
    Result := Node.GetAttribute(anName);
    Exit;
  end;
  
  // Look for name child node
  NameNode := Node.FindNode(ntName);
  if NameNode is TValuedSyntaxNode then
    Exit(TValuedSyntaxNode(NameNode).Value);
  if Assigned(NameNode) and NameNode.HasAttribute(anName) then
  begin
    Result := NameNode.GetAttribute(anName);
    Exit;
  end;
  
  // Look for identifier node
  NameNode := Node.FindNode(ntIdentifier);
  if Assigned(NameNode) and NameNode.HasAttribute(anName) then
    Result := NameNode.GetAttribute(anName);
end;

function TASTProcessor.GetParentClassName(Node: TSyntaxNode): string;
var
  TypeNode, IdentifierNode: TSyntaxNode;
begin
  Result := '';
  
  // Look for heritage (inheritance) information
  TypeNode := Node.FindNode([ntType]);
  if Assigned(TypeNode) then
  begin
    IdentifierNode := TypeNode.FindNode(ntIdentifier);
    if Assigned(IdentifierNode) and IdentifierNode.HasAttribute(anName) then
      Result := IdentifierNode.GetAttribute(anName);
  end;
end;

function TASTProcessor.GetImplementedInterfaces(Node: TSyntaxNode): TStringList;
var
  I: Integer;
  InterfaceNode: TSyntaxNode;
begin
  Result := TStringList.Create;
  
  // Look for interface implementations
  for I := 0 to Length(Node.ChildNodes) - 1 do
  begin
    InterfaceNode := Node.ChildNodes[I];
    if (InterfaceNode.Typ = ntIdentifier) and 
       InterfaceNode.HasAttribute(anName) then
    begin
      var InterfaceName := InterfaceNode.GetAttribute(anName);
      if InterfaceName.StartsWith('I') then // Interface naming convention
        Result.Add(InterfaceName);
    end;
  end;
end;

function TASTProcessor.GetVisibilityFromNode(Node: TSyntaxNode): string;
var
  ParentNode: TSyntaxNode;
begin
  Result := 'public'; // Default visibility
  
  ParentNode := Node.ParentNode;
  while Assigned(ParentNode) do
  begin
    case ParentNode.Typ of
      ntPrivate: Result := 'private';
      ntProtected: Result := 'protected';
      ntPublic: Result := 'public';
      ntPublished: Result := 'published';
    end;
    ParentNode := ParentNode.ParentNode;
  end;
end;

function SourceSpanJSON(const Span: TSourceSpan): TJSONObject;
begin
  Result:=TJSONObject.Create;
  Result.AddPair('fileName',Span.FileName);
  Result.AddPair('sourceId',TJSONNumber.Create(Span.SourceId));
  Result.AddPair('startOffset',TJSONNumber.Create(Span.StartOffset));
  Result.AddPair('endOffset',TJSONNumber.Create(Span.EndOffset));
  var Start:=TJSONObject.Create; Start.AddPair('line',TJSONNumber.Create(Span.StartLine));
  Start.AddPair('character',TJSONNumber.Create(Span.StartCharacter)); Result.AddPair('start',Start);
  var Finish:=TJSONObject.Create; Finish.AddPair('line',TJSONNumber.Create(Span.EndLine));
  Finish.AddPair('character',TJSONNumber.Create(Span.EndCharacter)); Result.AddPair('end',Finish);
  Result.AddPair('startSequence',TJSONNumber.Create(Span.StartSequence));
  Result.AddPair('endSequence',TJSONNumber.Create(Span.EndSequence));
end;

procedure TASTProcessor.ApplyNodeSource(Chunk: TCodeChunk; Node: TSyntaxNode);
const Kinds: array[TSourceRangeKind] of string=('unknown','token','exact','derived','partial');
var Spans: TSourceSpans; Selection: TSourceSpan; Obj: TJSONObject; Segments: TJSONArray;
begin
  Chunk.OwnerFileName:=FSourceFileName;
  if FFragmentMode then Exit;
  Spans:=Node.SourceSpans; if Length(Spans)=0 then Exit;
  Obj:=TJSONObject.Create;
  try
    Obj.AddPair('kind',Kinds[Node.SourceRangeKind]); Segments:=TJSONArray.Create;
    Obj.AddPair('positionEncoding','utf-16');
    Obj.AddPair('segments',Segments);
    for var Span in Spans do Segments.AddElement(SourceSpanJSON(Span));
    Chunk.SourceSpansJSON:=Obj.ToJSON;
  finally Obj.Free; end;
  Selection:=Node.SelectionSpan;
  if Selection.IsValid then
  begin
    Obj:=SourceSpanJSON(Selection);
    try Chunk.SelectionSpanJSON:=Obj.ToJSON; finally Obj.Free; end;
    Chunk.FileName:=Selection.FileName;
    Chunk.StartLine:=Selection.StartLine+1;
  end;
  if Length(Spans)=1 then
  begin
    Chunk.EndLine:=Spans[0].EndLine+1;
    if (Spans[0].EndCharacter=0) and (Spans[0].EndOffset>Spans[0].StartOffset) then
      Chunk.EndLine:=Chunk.EndLine-1;
  end;
end;

function TASTProcessor.ExtractNodeContent(Node: TSyntaxNode; const SourceCode: string): string;
var
  Lines: TStringList;
  StartLine, EndLine: Integer;
  I: Integer;
begin
  Result := '';
  
  if not Assigned(Node) then
    Exit;
    
  if not FFragmentMode and (Length(Node.SourceSpans)>0) then
  begin
    for var Span in Node.SourceSpans do
    begin
      var Text: string;
      if not FSourceTexts.TryGetValue(Span.FileName,Text) then
      begin Result:=''; Break; end;
      if Result<>'' then Result:=Result+sLineBreak;
      Result:=Result+Copy(Text,Span.StartOffset+1,Span.EndOffset-Span.StartOffset);
    end;
    if Result<>'' then Exit;
  end;

  StartLine := Node.Line;
  EndLine := StartLine;
  
  // For compound nodes, get the end line
  if Node is TCompoundSyntaxNode then
    EndLine := TCompoundSyntaxNode(Node).EndLine
  else
  begin
    // Estimate end line by looking at child nodes
    for I := 0 to Length(Node.ChildNodes) - 1 do
    begin
      if Node.ChildNodes[I].Line > EndLine then
        EndLine := Node.ChildNodes[I].Line;
    end;
  end;
  
  Lines := FSourceLines;
  if (Node.FileName <> '') and not SameText(Node.FileName, FSourceFileName) then
    FIncludedSources.TryGetValue(Node.FileName, Lines);
  if not Assigned(Lines) then Exit;
  if (StartLine > 0) and (StartLine <= Lines.Count) then
  begin
    for I := StartLine - 1 to Min(EndLine - 1, Lines.Count - 1) do
    begin
      if I >= 0 then
        Result := Result + Lines[I] + sLineBreak;
    end;
  end;
  
  Result := Trim(Result);
end;

function TASTProcessor.AssociateComments(Node: TSyntaxNode; Comments: TObjectList<TCommentNode>): string;
var
  I: Integer;
  Comment: TCommentNode;
  AssociatedComments: TStringList;
  NodeLine: Integer;
begin
  AssociatedComments := TStringList.Create;
  try
    NodeLine := Node.Line;
    
    // Look for comments immediately before the node (within 5 lines)
    for I := 0 to Comments.Count - 1 do
    begin
      Comment := Comments[I];
      
      // Comment should be before the node and close to it
      if (Comment.Line < NodeLine) and (Comment.Line >= NodeLine - 5) then
      begin
        // Clean up comment text
        var CommentText := Trim(Comment.Text);
        
        // Remove comment markers
        // Note: DelphiAST already strips the leading '//' from slash comments,
        // so '/// doc' arrives as '/ doc' and '// comment' arrives as ' comment'
        if CommentText.StartsWith('/') then
          CommentText := Trim(CommentText.Substring(1))  // Handle /// (third slash)
        else if CommentText.StartsWith('(*') and CommentText.EndsWith('*)') then
          CommentText := Trim(CommentText.Substring(2, CommentText.Length - 4))
        else if CommentText.StartsWith('{') and CommentText.EndsWith('}') then
          CommentText := Trim(CommentText.Substring(1, CommentText.Length - 2))
        else
          CommentText := Trim(CommentText);  // Handle // (already stripped)
        
        if CommentText <> '' then
          AssociatedComments.Add(CommentText);
      end;
    end;
    
    Result := AssociatedComments.Text.Trim;
  finally
    AssociatedComments.Free;
  end;
end;

procedure TASTProcessor.ProcessClassNode(Node: TSyntaxNode; const FileName, SourceCode: string; 
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
var
  Chunk: TCodeChunk;
begin
  Chunk := TCodeChunk.Create;
  Chunk.ChunkType := ctClass;
  Chunk.IsDeclaration := True;
  Chunk.FileName := FileName;
  Chunk.Name := GetNodeName(Node);
  Chunk.FullName := Chunk.Name;
  Chunk.StartLine := Node.Line;
  if Node is TCompoundSyntaxNode then
    Chunk.EndLine := TCompoundSyntaxNode(Node).EndLine
  else
    Chunk.EndLine := Node.Line;
  Chunk.Content := ExtractNodeContent(Node, SourceCode);
  ApplyNodeSource(Chunk,Node);
  Chunk.Comments := AssociateComments(Node, Comments);
  Chunk.ParentClass := GetParentClassName(Node);
  var TempInterfaces := GetImplementedInterfaces(Node);
  try
    Chunk.ImplementedInterfaces.AddStrings(TempInterfaces);
  finally
    TempInterfaces.Free;
  end;
  Chunk.Visibility := GetVisibilityFromNode(Node);
  
  Chunks.Add(Chunk);
end;

procedure TASTProcessor.ProcessInterfaceNode(Node: TSyntaxNode; const FileName, SourceCode: string; 
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
var
  Chunk: TCodeChunk;
begin
  Chunk := TCodeChunk.Create;
  Chunk.ChunkType := ctInterface;
  Chunk.IsDeclaration := True;
  Chunk.FileName := FileName;
  Chunk.Name := GetNodeName(Node);
  Chunk.FullName := Chunk.Name;
  Chunk.StartLine := Node.Line;
  if Node is TCompoundSyntaxNode then
    Chunk.EndLine := TCompoundSyntaxNode(Node).EndLine
  else
    Chunk.EndLine := Node.Line;
  Chunk.Content := ExtractNodeContent(Node, SourceCode);
  ApplyNodeSource(Chunk,Node);
  Chunk.Comments := AssociateComments(Node, Comments);
  Chunk.Visibility := GetVisibilityFromNode(Node);
  
  Chunks.Add(Chunk);
end;

procedure TASTProcessor.ProcessMethodNode(Node: TSyntaxNode; const FileName, SourceCode: string;
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList; ChunkType: TCodeChunkType;
  AIsImplementation: Boolean);
var
  Chunk: TCodeChunk;
  NormalizedFullName: string;
begin
  Chunk := TCodeChunk.Create;
  Chunk.ChunkType := ChunkType;  // Keep original type (function, procedure, etc.)
  Chunk.FileName := FileName;
  Chunk.Name := GetNodeName(Node);

  // Extract the full name of the method. This might need to be class-qualified.
  // For methods defined within a class, GetNodeName might only return the method name.
  // We need to build the FullName: ClassName.MethodName.
  var ParentClassNode := Node.ParentNode;
  while Assigned(ParentClassNode) and (ParentClassNode.Typ <> ntTypeDecl) do
    ParentClassNode := ParentClassNode.ParentNode;

  if Assigned(ParentClassNode) and ParentClassNode.HasAttribute(anName) then
    Chunk.FullName := ParentClassNode.GetAttribute(anName) + '.' + Chunk.Name
  else
    Chunk.FullName := Chunk.Name; // Not a method of a class, or parent not found

  Chunk.StartLine := Node.Line;
  if Node is TCompoundSyntaxNode then
    Chunk.EndLine := TCompoundSyntaxNode(Node).EndLine
  else
    Chunk.EndLine := Node.Line;
  Chunk.Content := ExtractNodeContent(Node, SourceCode);
  ApplyNodeSource(Chunk,Node);
  Chunk.Comments := AssociateComments(Node, Comments);
  Chunk.Visibility := GetVisibilityFromNode(Node);

  // Use AIsImplementation flag instead of checking chunk type
  Chunk.IsDeclaration := not AIsImplementation;

  if Chunk.IsDeclaration then
  begin
    Chunk.MethodSignature := ExtractNodeContent(Node, SourceCode);
    NormalizedFullName := LowerCase(Chunk.FullName);
    // Store declaration, replacing if already exists (e.g., from a different file)
    // This assumes the last declaration found is the most relevant, or that
    // multiple declarations (e.g., in different units for partial classes) don't conflict
    FMethodDeclarations.AddOrSetValue(NormalizedFullName, Chunk);
    Chunks.Add(Chunk); // Add declaration to the main list
  end
  else // This is an implementation
  begin
    NormalizedFullName := LowerCase(Chunk.FullName);
    // Try to find a matching declaration
    if FMethodDeclarations.ContainsKey(NormalizedFullName) then
    begin
      // If a declaration exists, we can link them or enrich the existing declaration
      // For now, let's just add the implementation as a separate chunk
      // The content of this chunk is the implementation body
      Chunks.Add(Chunk);
    end
    else
    begin
      // No matching declaration found, add it as a standalone implementation
      Chunks.Add(Chunk);
    end;
  end;
end;

procedure TASTProcessor.ProcessTypeNode(Node: TSyntaxNode; const FileName, SourceCode: string;
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
var
  Chunk: TCodeChunk;
begin
  Chunk := TCodeChunk.Create;
  Chunk.ChunkType := ctType;
  Chunk.IsDeclaration := True;
  Chunk.FileName := FileName;
  Chunk.Name := GetNodeName(Node);
  Chunk.FullName := Chunk.Name;
  Chunk.StartLine := Node.Line;
  if Node is TCompoundSyntaxNode then
    Chunk.EndLine := TCompoundSyntaxNode(Node).EndLine
  else
    Chunk.EndLine := Node.Line;
  Chunk.Content := ExtractNodeContent(Node, SourceCode);
  ApplyNodeSource(Chunk,Node);
  Chunk.Comments := AssociateComments(Node, Comments);
  Chunk.Visibility := GetVisibilityFromNode(Node);

  Chunks.Add(Chunk);
end;

procedure TASTProcessor.ProcessConstNode(Node: TSyntaxNode; const FileName, SourceCode: string;
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
var
  Chunk: TCodeChunk;
begin
  Chunk := TCodeChunk.Create;
  Chunk.ChunkType := ctConst;
  Chunk.IsDeclaration := True;
  Chunk.FileName := FileName;

  Chunk.Name := GetNodeName(Node);

  Chunk.FullName := Chunk.Name;
  Chunk.StartLine := Node.Line;
  if Node is TCompoundSyntaxNode then
    Chunk.EndLine := TCompoundSyntaxNode(Node).EndLine
  else
    Chunk.EndLine := Node.Line;
  Chunk.Content := ExtractNodeContent(Node, SourceCode);
  ApplyNodeSource(Chunk,Node);
  Chunk.Comments := AssociateComments(Node, Comments);
  Chunk.Visibility := GetVisibilityFromNode(Node);

  Chunks.Add(Chunk);
end;

procedure TASTProcessor.ProcessVarNode(Node: TSyntaxNode; const FileName, SourceCode: string;
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
var
  Chunk: TCodeChunk;
begin
  Chunk := TCodeChunk.Create;
  Chunk.ChunkType := ctVar;
  Chunk.IsDeclaration := True;
  Chunk.FileName := FileName;

  Chunk.Name := GetNodeName(Node);

  Chunk.FullName := Chunk.Name;
  Chunk.StartLine := Node.Line;
  if Node is TCompoundSyntaxNode then
    Chunk.EndLine := TCompoundSyntaxNode(Node).EndLine
  else
    Chunk.EndLine := Node.Line;
  Chunk.Content := ExtractNodeContent(Node, SourceCode);
  ApplyNodeSource(Chunk,Node);
  Chunk.Comments := AssociateComments(Node, Comments);
  Chunk.Visibility := GetVisibilityFromNode(Node);

  Chunks.Add(Chunk);
end;

procedure TASTProcessor.ProcessNode(Node: TSyntaxNode; const FileName, SourceCode: string;
  Comments: TObjectList<TCommentNode>; Chunks: TCodeChunkList);
type
  TProcessFrame = record
    Node: TSyntaxNode;
    FileName: string;
  end;
var Pending: TStack<TProcessFrame>; Current: TProcessFrame;

procedure Visit(Node: TSyntaxNode; const FileName: string);
var
  I: Integer;
  Origin: string;
  Frame: TProcessFrame;
begin
  if not Assigned(Node) then
    Exit;

  Origin := Node.FileName;
  if Origin = '' then Origin := FileName;
  // Process specific node types based on the current section
  case Node.Typ of
    ntTypeDecl:
      begin
        var DeclType := Node.FindNode(ntType);
        var Kind := '';
        if Assigned(DeclType) then Kind := DeclType.GetAttribute(anType);
        if SameText(Kind, 'class') then
          ProcessClassNode(Node, Origin, SourceCode, Comments, Chunks)
        else if SameText(Kind, 'interface') or SameText(Kind, 'dispinterface') then
          ProcessInterfaceNode(Node, Origin, SourceCode, Comments, Chunks)
        else
          ProcessTypeNode(Node, Origin, SourceCode, Comments, Chunks);
      end;
    ntMethod:
      begin
        var CurrentChunkType: TCodeChunkType;
        // Determine method type from attributes
        if Node.HasAttribute(anKind) then
        begin
          var MethodKind := Node.GetAttribute(anKind);
          if SameText(MethodKind, 'function') then
            CurrentChunkType := ctFunction
          else if SameText(MethodKind, 'procedure') then
            CurrentChunkType := ctProcedure
          else if SameText(MethodKind, 'constructor') then
            CurrentChunkType := ctConstructor
          else if SameText(MethodKind, 'destructor') then
            CurrentChunkType := ctDestructor
          else
            CurrentChunkType := ctFunction;
        end
        else
          CurrentChunkType := ctFunction; // Default for methods without explicit kind

        // Pass the section info to distinguish declarations from implementations
        ProcessMethodNode(Node, Origin, SourceCode, Comments, Chunks, CurrentChunkType,
          FCurrentSection = csImplementation);
      end;
    ntProperty:
      ProcessMethodNode(Node, Origin, SourceCode, Comments, Chunks, ctProperty);
    ntConstant, ntResourceString:
      begin
        ProcessConstNode(Node, Origin, SourceCode, Comments, Chunks);
        if Node.Typ = ntResourceString then
          Chunks.Last.ChunkType := ctResourceString;
      end;
    ntVariable:
      ProcessVarNode(Node, Origin, SourceCode, Comments, Chunks);
    ntAssign:
      if FFragmentMode or FNativeStatementFragment then
      begin
        var LHS := Node.FindNode([ntLHS, ntIdentifier]);
        if Assigned(LHS) then
        begin
          var Reference := TCodeChunk.Create;
          Reference.ChunkType := ctReference;
          Reference.Name := GetNodeName(LHS);
          Reference.FullName := Reference.Name;
          Reference.FileName := Origin;
          Reference.StartLine := LHS.Line;
          Reference.EndLine := Node.Line;
          Reference.Content := ExtractNodeContent(Node, SourceCode);
          Reference.IsDeclaration := False;
          ApplyNodeSource(Reference,Node);
          if not FFragmentMode and LHS.SelectionSpan.IsValid then
          begin
            var Selection := SourceSpanJSON(LHS.SelectionSpan);
            try Reference.SelectionSpanJSON := Selection.ToJSON;
            finally Selection.Free; end;
            Reference.FileName := LHS.SelectionSpan.FileName;
            Reference.StartLine := LHS.SelectionSpan.StartLine+1;
          end;
          Chunks.Add(Reference);
        end;
      end;
  end;

  Frame.FileName := Origin;
  for I := Integer(Node.ChildCount) - 1 downto 0 do
  begin Frame.Node:=Node.ChildNode[I]; Pending.Push(Frame); end;
end;

begin
  Pending:=TStack<TProcessFrame>.Create;
  try
    Current.Node:=Node; Current.FileName:=FileName; Pending.Push(Current);
    while Pending.Count>0 do
    begin Current:=Pending.Pop; Visit(Current.Node,Current.FileName); end;
  finally Pending.Free; end;
end;

function TASTProcessor.TryParseContent(const AContent, AFilePath: string;
  out AChunks: TCodeChunkList; AInterfaceOnly: Boolean; AUseDefines: Boolean;
  const AOriginalContent: string; AWin32: Boolean; AFragmentKind: TPasFragmentKind): Boolean;
var
  J: Integer;
  Builder: TPasSyntaxTreeBuilder;
  StringStream: TStringStream;
  SyntaxTree: TSyntaxNode;
  IncludeHandler: TIncludeHandler;
  TempChunks: TCodeChunkList;
begin
  Inc(FLastParseAttempts);
  Result := False;
  AChunks := nil;
  // Entries reference chunks owned by one parse attempt, never another file.
  FMethodDeclarations.Clear;
  TempChunks := TCodeChunkList.Create;

  Builder := TPasSyntaxTreeBuilder.Create;
  try
    StringStream := TStringStream.Create(AContent, TEncoding.UTF8);
    try
      if AOriginalContent<>'' then FSourceTexts.AddOrSetValue(AFilePath,AOriginalContent)
      else FSourceTexts.AddOrSetValue(AFilePath,AContent);
      IncludeHandler := TIncludeHandler.Create(AFilePath, FIncludedSources, FContext, FSourceTexts, AUseDefines);
      Builder.IncludeHandler := IncludeHandler;
      if Assigned(FContext) then FContext.ApplyTo(Builder)
      else Builder.InitDefinesDefinedByCompiler;
      if AWin32 and not Assigned(FContext) then
      begin
        Builder.RemoveDefine('WIN64');
        Builder.RemoveDefine('CPUX64');
        Builder.RemoveDefine('CPU64');
        Builder.RemoveDefine('CPU64BITS');
        Builder.AddDefine('WIN32');
        Builder.AddDefine('CPUX86');
        Builder.AddDefine('CPU386');
        Builder.AddDefine('CPU32');
        Builder.AddDefine('CPU32BITS');
      end;
      Builder.UseDefines := AUseDefines;
      Builder.InterfaceOnly := AInterfaceOnly;
      Builder.FragmentKind := AFragmentKind;
      FNativeStatementFragment := AFragmentKind = pfStatements;
      FCurrentSection := csInterface;
      if AFragmentKind in [pfImplementationDeclarations, pfStatements] then
        FCurrentSection := csImplementation;

      try
        SyntaxTree := Builder.Run(StringStream, AFilePath);
        try
          if AInterfaceOnly and (Builder.Lexer.Lexer.TokenID <> ptImplementation) then
            raise Exception.Create('Interface parsing stopped before implementation');
          // Each processor owns its cache; parallel workers use separate instances.
          // Refresh on every parse attempt, including preprocessed content.
          if AOriginalContent <> '' then FSourceLines.Text := AOriginalContent
          else FSourceLines.Text := AContent;
          FSourceFileName := AFilePath;
          if not FFragmentMode and (SyntaxTree.Typ in [ntUnit, ntProgram, ntLibrary, ntPackage]) and SyntaxTree.HasAttribute(anName) then
          begin
            var UnitChunk := TCodeChunk.Create;
            UnitChunk.ChunkType := ctUnit;
            case SyntaxTree.Typ of
              ntProgram: UnitChunk.ChunkType := ctProgram;
              ntLibrary: UnitChunk.ChunkType := ctLibrary;
              ntPackage: UnitChunk.ChunkType := ctPackage;
            end;
            UnitChunk.Name := SyntaxTree.GetAttribute(anName);
            UnitChunk.FullName := UnitChunk.Name;
            UnitChunk.FileName := AFilePath;
            UnitChunk.IsDeclaration := True;
            UnitChunk.StartLine := 1;
            for var LineNo := 0 to FSourceLines.Count - 1 do
              if TRegEx.IsMatch(FSourceLines[LineNo], '(?i)^\s*(?:unit|program|library|package)\s') then
              begin
                UnitChunk.StartLine := LineNo + 1;
                Break;
              end;
            UnitChunk.EndLine := UnitChunk.StartLine;
            UnitChunk.Content := FSourceLines[UnitChunk.StartLine - 1];
            ApplyNodeSource(UnitChunk,SyntaxTree);
            var ContextKey: string := '';
            if FContext is TIndexContext then ContextKey:=TIndexContext(FContext).Fingerprint;
            UnitChunk.ScopeGraphJSON:=ScopeGraphJSON(SyntaxTree,ContextKey,FSourceTexts);
            TempChunks.Add(UnitChunk);
          end;
          for J := 0 to Length(SyntaxTree.ChildNodes) - 1 do
          begin
            var ChildNode := SyntaxTree.ChildNodes[J];
            case ChildNode.Typ of
              ntInterface:
                FCurrentSection := csInterface;
              ntImplementation:
                FCurrentSection := csImplementation;
            end;
            ProcessNode(ChildNode, AFilePath, AContent, Builder.Comments, TempChunks);
          end;
          for var Chunk in TempChunks do Chunk.OwnerFileName:=AFilePath;
          // Parse succeeded - transfer ownership
          AChunks := TempChunks;
          TempChunks := nil;
          Result := True;
          if AInterfaceOnly then FLastParseMode := 'interface'
          else FLastParseMode := 'full';
          case AFragmentKind of
            pfInterfaceDeclarations: FLastParseMode := 'fragment-interface';
            pfImplementationDeclarations: FLastParseMode := 'fragment-implementation';
            pfStatements: FLastParseMode := 'fragment-statements';
          end;
          FLastParseError := '';
        finally
          SyntaxTree.Free;
        end;
      except
        on E: Exception do
        begin
          FLastParseError := E.ClassName + ': ' + E.Message;
          if E is EParserException then
            FLastParseError := Format('%s:%d:%d: %s',
              [EParserException(E).FileName, EParserException(E).Line,
               EParserException(E).Col, E.Message]);
          if FCollectDiagnostics and not FLastAttemptErrors.Contains(FLastParseError) then
            FLastAttemptErrors.Add(FLastParseError);
        end;
      end;
    finally
      StringStream.Free;
    end;
  finally
    FNativeStatementFragment := False;
    Builder.Free;
    TempChunks.Free; // Free if still owned (parse failed)
  end;
end;

function MaskSourceComments(const S: string): string;
var
  I, J, Depth: Integer;
begin
  Result := S;
  I := 1;
  while I <= Length(S) do
  begin
    if S[I] = '''' then
    begin
      Inc(I);
      while I <= Length(S) do
      begin
        if S[I] = '''' then
        begin
          Inc(I);
          if (I > Length(S)) or (S[I] <> '''') then Break;
        end;
        Inc(I);
      end;
      Continue;
    end;
    J := I;
    if (S[I] = '{') and (I < Length(S)) and (S[I + 1] <> '$') then
    begin
      Depth := 1;
      Inc(J);
      while (J <= Length(S)) and (Depth > 0) do
      begin
        if S[J] = '{' then Inc(Depth)
        else if S[J] = '}' then Dec(Depth);
        Inc(J);
      end;
    end
    else if (I < Length(S)) and (Copy(S, I, 2) = '//') then
    begin
      while (J <= Length(S)) and not CharInSet(S[J], [#10, #13]) do Inc(J);
    end
    else if (I < Length(S)) and (Copy(S, I, 2) = '(*') and
            ((I + 2 > Length(S)) or (S[I + 2] <> '$')) then
    begin
      Inc(J, 2);
      while (J < Length(S)) and (Copy(S, J, 2) <> '*)') do Inc(J);
      J := Min(J + 2, Length(S) + 1);
    end;
    if J > I then
    begin
      while I < J do
      begin
        if not CharInSet(Result[I], [#10, #13]) then Result[I] := ' ';
        Inc(I);
      end;
    end
    else Inc(I);
  end;
end;

function TASTProcessor.TrySourceFragments(const AContent, AFilePath: string;
  out AChunks: TCodeChunkList): Boolean;
var
  Masked, Prefix, Wrapped, EmptyMode: string;
  Matches: TMatchCollection;
  FragmentChunks: TCodeChunkList;
begin
  Result := False;
  AChunks := TCodeChunkList.Create;
  EmptyMode := '';
  // Parse native fragment contexts without synthetic headers or shifted ranges.
  // Unknown tokens are rejected; this does not relax complete-module parsing.
  for var Kind := pfInterfaceDeclarations to pfStatements do
    if TryParseContent(AContent, AFilePath, FragmentChunks, False, True,
      AContent, False, Kind) then
    begin
      if FragmentChunks.Count > 0 then
      begin
        AChunks.Free;
        AChunks := FragmentChunks;
        Exit(True);
      end;
      if EmptyMode = '' then EmptyMode := FLastParseMode + '-empty';
      FragmentChunks.Free;
    end;
  if Assigned(FContext) then
  begin
    if EmptyMode <> '' then
    begin FLastParseMode := EmptyMode; FLastParseError := ''; Exit(True); end;
    Exit(False);
  end;
  Masked := MaskSourceComments(AContent);
  FFragmentMode := True;
  try
    // Source snippets may contain complete routine implementations without a
    // unit header. Keep the first source line unchanged by putting the wrapper
    // on that same line; fragment metadata is taken from the original text.
    if TRegEx.IsMatch(Masked, '(?is)^\s*(?:class\s+)?(?:procedure|function|constructor|destructor)\b') then
    begin
      Wrapped := 'unit __lookup_fragment; interface implementation ' + Masked + ' end.';
      if TryParseContent(Wrapped, AFilePath, FragmentChunks, False, True, AContent) then
      begin
        AChunks.Free;
        AChunks := FragmentChunks;
        FLastParseMode := 'fragment-routines';
        Exit(AChunks.Count > 0);
      end;
    end;
    Matches := TRegEx.Matches(Masked,
      '(?ms)^[ \t]*\w+\s*=\s*class\b.*?^[ \t]*end\s*;');
    for var Match in Matches do
    begin
      Prefix := Copy(Masked, 1, Match.Index - 1);
      for var I := 1 to Length(Prefix) do
        if not CharInSet(Prefix[I], [#10, #13]) then Prefix[I] := ' ';
      Wrapped := Prefix + 'unit __lookup_fragment; interface type ' +
        Match.Value + ' implementation end.';
      if TryParseContent(Wrapped, AFilePath, FragmentChunks, False, False, AContent) then
      begin
        FragmentChunks.MoveTo(AChunks);
        FragmentChunks.Free;
      end;
    end;
    if AChunks.Count > 0 then
    begin
      FLastParseMode := 'fragment-declarations';
      Exit(True);
    end;
    Wrapped := 'program __lookup_fragment; begin ' + Masked + ' end.';
    if TryParseContent(Wrapped, AFilePath, FragmentChunks, False, False, AContent) then
    begin
      AChunks.Free;
      AChunks := FragmentChunks;
      FLastParseMode := 'fragment-statements';
      Result := AChunks.Count > 0;
      if not Result and (EmptyMode = '') then EmptyMode := 'fragment-statements-empty';
    end;
    if not Result and (EmptyMode <> '') then
    begin FLastParseMode := EmptyMode; FLastParseError := ''; Result := True; end;
  finally
    FFragmentMode := False;
  end;
end;

function TASTProcessor.ProcessSingleFile(AParsedFile: TParsedFile): TCodeChunkList;
var
  Content, FirstError, BestMode: string;
  Candidate, Best: TCodeChunkList;
  Phase, Attempt: Integer;
begin
  Result := nil;
  FLastParseError := '';
  FLastFullParseError := '';
  FLastParseAttempts := 0;
  FLastAttemptErrors.Clear;
  FLastParseMode := 'failed';
  FIncludedSources.Clear;
  FSourceTexts.Clear;
  if not Assigned(AParsedFile) then
  begin
    Result := TCodeChunkList.Create;
    Exit;
  end;

  try
  Best := nil;
  FirstError := '';
  for Phase := 0 to 1 do
  begin
    if Assigned(FContext) and (Phase > 0) then Break;
    if Phase = 0 then Content := AParsedFile.Content
    else Content := MaskSourceComments(AParsedFile.Content);
    for Attempt := 0 to 5 do
    begin
      if Assigned(FContext) and (Attempt > 1) then Break;
      if TryParseContent(Content, AParsedFile.FilePath, Candidate,
        Odd(Attempt), (Attempt < 2) or (Attempt >= 4), AParsedFile.Content, Attempt >= 4) then
      begin
        // A valid package contains imports, not declarations that an alternate
        // platform can recover. Repeating a successful package parse changes
        // neither its root symbol nor the preferred snapshot.
        if (Candidate.Count > 1) or
           ((Candidate.Count = 1) and (Candidate[0].ChunkType = ctPackage)) then
        begin
          Best.Free;
          if Attempt >= 4 then FLastParseMode := 'win32-' + FLastParseMode
          else if Attempt >= 2 then FLastParseMode := 'conditional-' + FLastParseMode;
          if Phase = 1 then FLastParseMode := 'comment-recovery-' + FLastParseMode;
          Exit(Candidate);
        end;
        if not Assigned(Best) or (Candidate.Count > Best.Count) then
        begin
          Best.Free;
          Best := Candidate;
          BestMode := FLastParseMode;
        end
        else Candidate.Free;
      end
      else
      begin
        if FirstError = '' then FirstError := FLastParseError;
        if (Phase = 0) and (Attempt = 0) then FLastFullParseError := FLastParseError;
      end;
    end;
  end;
  if Assigned(Best) and (Best.Count > 0) then
  begin
    FLastParseMode := BestMode;
    FLastParseError := '';
    Exit(Best);
  end;
  Best.Free;
  if TrySourceFragments(AParsedFile.Content, AParsedFile.FilePath, Result) then
  begin
    FLastParseError := '';
    Exit;
  end;
  if Result = nil then Result := TCodeChunkList.Create;
  FLastParseMode := 'failed';
  if FirstError <> '' then FLastParseError := FirstError;
  WriteLn(Format(#13'  [WARN] Failed to parse %s: %s',
    [ExtractFileName(AParsedFile.FilePath), FLastParseError]));
  finally
    // Chunks own their strings/serialized ranges. Input scratch data is no
    // longer needed during SQL writes or while reading the following file.
    FMethodDeclarations.Clear;
    FSourceLines.Clear;
    FSourceTexts.Clear;
    FIncludedSources.Clear;
    FSourceFileName := '';
  end;
end;

function TASTProcessor.ProcessFiles(AFiles: TStringList; AKeepUnparsedFiles: Boolean): TCodeChunkList;
var
  I: Integer;
  ParsedFile: TParsedFile;
  FileChunks: TCodeChunkList;
  Stopwatch: TStopwatch;
  ElapsedSec: Double;
  ETASec: Integer;
  ETAStr, ProgressStr: string;
  // Hybrid ETA variables
  TotalBytes, BytesProcessed, RemainingBytes: Int64;
  ChunksFromFile: Integer;
  ChunksPerSec, BytesPerSec: Double;
  EstimatedRemainingChunks: Double;
  AvgChunksPerByte: Double;
begin
  Result := TCodeChunkList.Create;
  Stopwatch := TStopwatch.StartNew;

  // Calculate total bytes upfront for better ETA estimation
  TotalBytes := 0;
  for I := 0 to AFiles.Count - 1 do
  begin
    ParsedFile := TParsedFile(AFiles.Objects[I]);
    if Assigned(ParsedFile) then
      TotalBytes := TotalBytes + Length(ParsedFile.Content);
  end;
  BytesProcessed := 0;

  try
    try
    for I := 0 to AFiles.Count - 1 do
    begin
      ParsedFile := TParsedFile(AFiles.Objects[I]);
      if Assigned(ParsedFile) then
      begin
        // Show progress with hybrid ETA after first few files
        if (I > 0) and (AFiles.Count > 5) then
        begin
          ElapsedSec := Stopwatch.ElapsedMilliseconds / 1000;
          if (ElapsedSec > 0) and (BytesProcessed > 0) then
          begin
            RemainingBytes := TotalBytes - BytesProcessed;

            // Hybrid ETA: use chunks/byte ratio to estimate remaining work
            if Result.Count > 0 then
            begin
              // Calculate rates
              ChunksPerSec := Result.Count / ElapsedSec;
              AvgChunksPerByte := Result.Count / BytesProcessed;

              // Estimate remaining chunks based on remaining bytes
              EstimatedRemainingChunks := RemainingBytes * AvgChunksPerByte;

              // ETA based on estimated remaining chunks
              if ChunksPerSec > 0 then
                ETASec := Round(EstimatedRemainingChunks / ChunksPerSec)
              else
                ETASec := 0;
            end
            else
            begin
              // Fallback to bytes-based if no chunks yet
              BytesPerSec := BytesProcessed / ElapsedSec;
              if BytesPerSec > 0 then
                ETASec := Round(RemainingBytes / BytesPerSec)
              else
                ETASec := 0;
            end;

            if ETASec >= 3600 then
              ETAStr := Format('%d:%02d:%02d', [ETASec div 3600, (ETASec mod 3600) div 60, ETASec mod 60])
            else
              ETAStr := Format('%d:%02d', [ETASec div 60, ETASec mod 60]);
            ProgressStr := Format('[%d/%d %.0f%% ETA:%s] ', [I + 1, AFiles.Count, ((I + 1) / AFiles.Count) * 100, ETAStr]);
          end
          else
            ProgressStr := Format('[%d/%d] ', [I + 1, AFiles.Count]);
        end
        else
          ProgressStr := Format('[%d/%d] ', [I + 1, AFiles.Count]);

        // Use ProcessSingleFile to parse this file
        FileChunks := ProcessSingleFile(ParsedFile);
        try
          if AKeepUnparsedFiles then FileChunks.RetainUnparsedFile(ParsedFile);
          ChunksFromFile := FileChunks.Count;

          // Move chunks to result (extract to avoid double-free)
          FileChunks.MoveTo(Result);

          // Single updating line with all info
          Write(Format(#13'%s%s: %d chunks | Total: %d        ',
            [ProgressStr, ExtractFileName(ParsedFile.FilePath), ChunksFromFile, Result.Count]));
          Flush(Output);
        finally
          FileChunks.Free;
        end;

        // Update bytes processed for ETA calculation
        BytesProcessed := BytesProcessed + Length(ParsedFile.Content);
      end;
    end;

    // Clear progress line and show final summary
    WriteLn(Format(#13'[AST] Processed %d files, generated %d chunks                              ',
      [AFiles.Count, Result.Count]));

    except
      on E: Exception do
      begin
        Result.Free;
        raise Exception.CreateFmt('Failed to process files with DelphiAST: %s', [E.Message]);
      end;
    end;
  finally
    // The processor owns this dictionary until destruction and may be reused.
    FMethodDeclarations.Clear;
  end;
end;

end.
