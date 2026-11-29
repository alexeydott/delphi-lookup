unit uIndexContext;

interface

uses System.SysUtils, DelphiAST.Context;

type
  TIndexContext = class(TPasParserContext)
  private
    FFingerprint, FWorkspace, FProject, FPlatform, FManifest: string;
  public
    class function Load(const FileName: string): TIndexContext; static;
    class function PrepareDatabase(const Database: string; Context: TIndexContext): Boolean; static;
    procedure StoreMetadata(const Database: string);
    property Fingerprint: string read FFingerprint;
    property Workspace: string read FWorkspace;
  end;

implementation

uses System.JSON, System.IOUtils, System.Hash, Data.DB, FireDAC.Comp.Client,
  FireDAC.Stan.Param, uDatabaseConnection;

class function TIndexContext.Load(const FileName: string): TIndexContext;
var Text: string; Obj: TJSONObject; Parsed: TJSONValue;
  procedure VerifyFiles(const Key: string);
  var Files: TJSONObject; Checksum: string;
  begin
    Files := Obj.GetValue<TJSONObject>(Key, nil);
    if Files = nil then Exit;
    for var Pair in Files do
    begin
      if FileExists(Pair.JsonString.Value) then
      begin
        var Stream := TFile.OpenRead(Pair.JsonString.Value);
        try Checksum := LowerCase(THashSHA2.GetHashString(Stream)); finally Stream.Free; end;
      end
      else Checksum := 'missing';
      if not SameText(Checksum, Pair.JsonValue.Value) then
        raise Exception.Create('Index context dependencies changed; regenerate the context snapshot');
    end;
  end;
  function Strings(const Key: string): TArray<string>;
  var Items: TJSONArray; I: Integer;
  begin
    Items := Obj.GetValue<TJSONArray>(Key);
    if Items = nil then raise Exception.Create('Missing index context array: ' + Key);
    SetLength(Result, Items.Count);
    for I := 0 to Items.Count - 1 do
    begin
      if not (Items.Items[I] is TJSONString) then
        raise Exception.Create('Index context array must contain strings: ' + Key);
      Result[I] := Items.Items[I].Value;
    end;
  end;
begin
  Text := TFile.ReadAllText(FileName, TEncoding.UTF8);
  Parsed := TJSONObject.ParseJSONValue(Text);
  if not (Parsed is TJSONObject) then
  begin Parsed.Free; raise Exception.Create('Invalid index context JSON'); end;
  Obj := TJSONObject(Parsed);
  try
    if Obj.GetValue<Integer>('schemaVersion') <> 1 then
      raise Exception.Create('Unsupported index context schema');
    VerifyFiles('configurationFiles');
    VerifyFiles('includeDependencies');
    Result := TIndexContext.Create(Obj.GetValue<Double>('compilerVersion'),
      Obj.GetValue<Double>('rtlVersion'), Strings('defines'), Strings('includePaths'),
      Strings('searchPaths') + Strings('browsingPaths'));
    try
      Result.FWorkspace := Obj.GetValue<string>('workspace');
      Result.FProject := Obj.GetValue<string>('project');
      Result.FPlatform := Obj.GetValue<string>('platform');
      if not TPath.IsPathRooted(Result.FWorkspace) or not TPath.IsPathRooted(Result.FProject) or
         not TPath.IsPathRooted(Obj.GetValue<string>('delphiRoot')) then
        raise Exception.Create('Index context requires absolute IDE, workspace and project paths');
      if not SameText(Result.FPlatform, 'Win32') and not SameText(Result.FPlatform, 'Win64') then
        raise Exception.Create('Unsupported index context platform');
      for var Path in Result.IncludePaths + Result.SearchPaths do
        if not TPath.IsPathRooted(Path) then
          raise Exception.Create('Index context requires absolute include/search paths');
      for var Define in Result.Defines do
        if (SameText(Define, 'WIN32') and not SameText(Result.FPlatform, 'Win32')) or
           (SameText(Define, 'WIN64') and not SameText(Result.FPlatform, 'Win64')) then
          raise Exception.Create('Index context contains contradictory platform symbols');
      Result.FFingerprint := LowerCase(THashSHA2.GetHashString(Text));
      Result.FManifest := ExpandFileName(FileName);
    except
      Result.Free;
      raise;
    end;
  finally Obj.Free; end;
end;

class function TIndexContext.PrepareDatabase(const Database: string; Context: TIndexContext): Boolean;
var Conn: TFDConnection; Query: TFDQuery; Stored: string;
  function Value(const Key: string): string;
  begin
    Query.Open('SELECT value FROM metadata WHERE key=:key', [Key]);
    try
      if Query.Eof then Result := '' else Result := Query.Fields[0].AsString;
    finally Query.Close; end;
  end;
  function HasTable(const Name: string): Boolean;
  begin
    Query.Open('SELECT 1 FROM sqlite_master WHERE name=:name', [Name]);
    try Result := not Query.Eof; finally Query.Close; end;
  end;
begin
  Result := False;
  if not FileExists(Database) then Exit;
  Conn := TFDConnection.Create(nil); Query := TFDQuery.Create(nil);
  try
    TDatabaseConnectionHelper.ConfigureConnectionCreate(Conn, Database, True);
    Conn.Open; Query.Connection := Conn;
    if not HasTable('metadata') then Exit;
    Stored := Value('index_context_fingerprint');
    if Context = nil then
    begin
      if Stored <> '' then raise Exception.Create('Context-bound database requires --index-context');
      Exit;
    end;
    if Stored = Context.Fingerprint then
    begin
      Query.Open('SELECT 1 FROM pragma_table_info(''symbols'') WHERE name=''owner_file_path''');
      try
        // Pre-span project caches cannot identify the owners of include symbols.
        if not Query.Eof then Exit;
      finally Query.Close; end;
    end;
    if Stored = '' then
      raise Exception.Create('Use a new dedicated database for the selected index context');
    if not SameText(Value('index_context_workspace'), Context.Workspace) or
       not SameText(Value('index_context_project'), Context.FProject) then
      raise Exception.Create('Use a separate database for another workspace or project');
    if HasTable('vec_embeddings') then TDatabaseConnectionHelper.LoadVec0Extension(Conn);
    // This database belongs exclusively to this project's context. Its derived
    // data must not survive a target/define/path/include change.
    Conn.StartTransaction;
    try
      if HasTable('symbols_fts') then Conn.ExecSQL('INSERT INTO symbols_fts(symbols_fts) VALUES (''delete-all'')');
      for var Name in ['vec_embeddings', 'symbols', 'query_cache', 'query_log',
        'file_hashes', 'indexed_files', 'indexed_folders'] do
        if HasTable(Name) then Conn.ExecSQL('DELETE FROM ' + Name);
      Conn.Commit;
    except Conn.Rollback; raise; end;
    Result := True;
  finally Query.Free; Conn.Free; end;
end;

procedure TIndexContext.StoreMetadata(const Database: string);
var Conn: TFDConnection;
  procedure Store(const Key, Value: string);
  begin Conn.ExecSQL('INSERT OR REPLACE INTO metadata(key,value) VALUES(:key,:value)', [Key, Value]); end;
begin
  if not FileExists(Database) then Exit;
  var Verified := Load(FManifest);
  try
    if Verified.Fingerprint <> FFingerprint then
      raise Exception.Create('Index context changed while indexing; regenerate the snapshot');
  finally Verified.Free; end;
  Conn := TFDConnection.Create(nil);
  try
    TDatabaseConnectionHelper.ConfigureConnectionCreate(Conn, Database, False); Conn.Open;
    Conn.StartTransaction;
    try
      Store('index_context_fingerprint', FFingerprint);
      Store('index_context_workspace', FWorkspace);
      Store('index_context_project', FProject);
      Store('index_context_platform', FPlatform);
      Conn.Commit;
    except Conn.Rollback; raise; end;
  finally Conn.Free; end;
end;

end.
