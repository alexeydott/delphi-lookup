unit uScopeGraph;

interface

uses System.Generics.Collections, DelphiAST.Classes;

function ScopeGraphJSON(Root: TSyntaxNode; const ConfigurationKey: string;
  Snapshots: TDictionary<string,string>): string;

implementation

uses System.SysUtils, System.JSON, System.Hash, DelphiAST.Scopes, DelphiAST.Source;

function PositionJSON(Line, Character: Integer): TJSONObject;
begin
  Result:=TJSONObject.Create;
  Result.AddPair('line',TJSONNumber.Create(Line));
  Result.AddPair('character',TJSONNumber.Create(Character));
end;

function SpanJSON(const Span: TSourceSpan): TJSONObject;
begin
  Result:=TJSONObject.Create;
  Result.AddPair('fileName',Span.FileName);
  Result.AddPair('sourceId',TJSONNumber.Create(Span.SourceId));
  Result.AddPair('startOffset',TJSONNumber.Create(Span.StartOffset));
  Result.AddPair('endOffset',TJSONNumber.Create(Span.EndOffset));
  Result.AddPair('start',PositionJSON(Span.StartLine,Span.StartCharacter));
  Result.AddPair('end',PositionJSON(Span.EndLine,Span.EndCharacter));
  Result.AddPair('startSequence',TJSONNumber.Create(Span.StartSequence));
  Result.AddPair('endSequence',TJSONNumber.Create(Span.EndSequence));
end;

function SpansJSON(const Spans: TSourceSpans): TJSONArray;
var Span: TSourceSpan;
begin
  Result:=TJSONArray.Create;
  for Span in Spans do Result.AddElement(SpanJSON(Span));
end;

function ScopeGraphJSON(Root: TSyntaxNode; const ConfigurationKey: string;
  Snapshots: TDictionary<string,string>): string;
var Graph: TScopeGraph; Obj, Entry, Hashes: TJSONObject; Items, Ancestors: TJSONArray;
  Scope: TScopeInfo; Declaration: TScopeDeclaration; Import: TScopeImport;
  Snapshot: TPair<string,string>; Name: string;
begin
  Graph:=TScopeGraph.Create(Root,ConfigurationKey); Obj:=TJSONObject.Create;
  try
    Obj.AddPair('schemaVersion',TJSONNumber.Create(1));
    Obj.AddPair('unitName',Graph.UnitName); Obj.AddPair('owner',Graph.OwnerFile);
    Obj.AddPair('configurationKey',Graph.ConfigurationKey);
    Obj.AddPair('complete',TJSONBool.Create(Graph.Complete));
    Hashes:=TJSONObject.Create; Obj.AddPair('sourceHashes',Hashes);
    for Snapshot in Snapshots do
      Hashes.AddPair(Snapshot.Key,LowerCase(THashSHA2.GetHashString(Snapshot.Value)));
    Items:=TJSONArray.Create; Obj.AddPair('scopes',Items);
    for Scope in Graph.Scopes do
    begin
      Entry:=TJSONObject.Create; Items.AddElement(Entry);
      Entry.AddPair('id',TJSONNumber.Create(Scope.Id));
      Entry.AddPair('parentId',TJSONNumber.Create(Scope.ParentId));
      Entry.AddPair('declarationId',TJSONNumber.Create(Scope.DeclarationId));
      Entry.AddPair('name',Scope.Name); Entry.AddPair('kind',Scope.Kind);
      Entry.AddPair('section',Scope.Section); Entry.AddPair('ownerTypeName',Scope.OwnerTypeName);
      Entry.AddPair('spans',SpansJSON(Scope.Spans));
    end;
    Items:=TJSONArray.Create; Obj.AddPair('declarations',Items);
    for Declaration in Graph.Declarations do
    begin
      Entry:=TJSONObject.Create; Items.AddElement(Entry);
      Entry.AddPair('id',TJSONNumber.Create(Declaration.Id));
      Entry.AddPair('scopeId',TJSONNumber.Create(Declaration.ScopeId));
      Entry.AddPair('memberScopeId',TJSONNumber.Create(Declaration.MemberScopeId));
      Entry.AddPair('name',Declaration.Name); Entry.AddPair('qualifiedName',Declaration.QualifiedName);
      Entry.AddPair('kind',Declaration.Kind); Entry.AddPair('section',Declaration.Section);
      Entry.AddPair('visibility',Declaration.Visibility); Entry.AddPair('typeName',Declaration.TypeName);
      Entry.AddPair('isImplementation',TJSONBool.Create(Declaration.IsImplementation));
      if Declaration.Selection.IsValid then Entry.AddPair('selection',SpanJSON(Declaration.Selection));
      Entry.AddPair('spans',SpansJSON(Declaration.Spans));
      Ancestors:=TJSONArray.Create; Entry.AddPair('ancestorNames',Ancestors);
      for Name in Declaration.AncestorNames do Ancestors.Add(Name);
    end;
    Items:=TJSONArray.Create; Obj.AddPair('imports',Items);
    for Import in Graph.Imports do
    begin
      Entry:=TJSONObject.Create; Items.AddElement(Entry);
      Entry.AddPair('unitName',Import.UnitName); Entry.AddPair('path',Import.Path);
      Entry.AddPair('section',Import.Section); Entry.AddPair('order',TJSONNumber.Create(Import.Order));
      Entry.AddPair('scopeId',TJSONNumber.Create(Import.ScopeId)); Entry.AddPair('spans',SpansJSON(Import.Spans));
    end;
    Result:=Obj.ToJSON;
  finally Obj.Free; Graph.Free; end;
end;
end.
