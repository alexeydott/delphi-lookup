program ASTCoverage;

{$APPTYPE CONSOLE}

uses
  System.SysUtils, System.Classes, System.JSON, System.IOUtils, System.Diagnostics,
  System.Generics.Collections, DelphiAST, DelphiAST.Classes, DelphiAST.Consts,
  SimpleParser.Lexer.Types, DelphiAST.Source,
  uASTProcessor in '..\uASTProcessor.pas',
  uIndexContext in '..\uIndexContext.pas',
  uDatabaseBuilder in '..\uDatabaseBuilder.pas',
  uIndexerEmbeddings.Ollama in '..\uIndexerEmbeddings.Ollama.pas',
  uFolderScanner in '..\uFolderScanner.pas',
  uParallelFolderScanner in '..\uParallelFolderScanner.pas',
  uIndexFileFilter in '..\uIndexFileFilter.pas';

function OpenDiagnosticReport(const FileName: string): TStreamWriter;
var Stream: TFileStream;
begin
  // Keep a growing local audit observable without allowing a second writer.
  Stream := TFileStream.Create(FileName, fmCreate);
  Stream.Free;
  Stream := TFileStream.Create(FileName, fmOpenWrite or fmShareDenyWrite);
  try
    Result := TStreamWriter.Create(Stream, TEncoding.UTF8);
    Result.OwnStream;
  except Stream.Free; raise; end;
end;

procedure AuditDiagnostics(const Manifest, OutputFile, ContextFile: string);
var Files: TStringList; Processor: TASTProcessor; Parsed: TParsedFile;
  Chunks: TCodeChunkList; Writer: TStreamWriter; Entry: TJSONObject;
  Path: string; Clock: TStopwatch; Context: TIndexContext; Errors: TJSONArray;
begin
  Context:=nil;
  Files:=nil; Processor:=nil; Writer:=nil;
  try
    if ContextFile<>'' then Context:=TIndexContext.Load(ContextFile);
    Files := TStringList.Create;
    Processor := TASTProcessor.Create(Context, True);
    Writer := OpenDiagnosticReport(OutputFile);
    Writer.AutoFlush := True;
    Files.LoadFromFile(Manifest, TEncoding.UTF8);
    for Path in Files do
    begin
      Entry := TJSONObject.Create;
      Parsed := TParsedFile.Create(Path, ReadSourceFile(Path));
      try
        Clock := TStopwatch.StartNew;
        Chunks := Processor.ProcessSingleFile(Parsed);
        try
          Entry.AddPair('file', Path);
          Entry.AddPair('characters', TJSONNumber.Create(Length(Parsed.Content)));
          Entry.AddPair('chunks', TJSONNumber.Create(Chunks.Count));
          Entry.AddPair('mode', Processor.LastParseMode);
          Entry.AddPair('attempts', TJSONNumber.Create(Processor.LastParseAttempts));
          Entry.AddPair('error', Processor.LastParseError);
          Entry.AddPair('originalError', Processor.LastFullParseError);
          Errors:=TJSONArray.Create;
          Entry.AddPair('attemptErrors',Errors);
          for var Error in Processor.LastAttemptErrors do Errors.Add(Error);
          if Assigned(Context) then Entry.AddPair('contextFingerprint',Context.Fingerprint);
          Entry.AddPair('seconds', TJSONNumber.Create(Clock.ElapsedTicks / TStopwatch.Frequency));
          Writer.WriteLine(Entry.ToJSON);
        finally Chunks.Free; end;
      finally Parsed.Free; Entry.Free; end;
    end;
  finally Writer.Free; Processor.Free; Files.Free; Context.Free; end;
end;

procedure AuditVariants(const Manifest, OutputFile: string);
var Files: TStringList; Writer: TStreamWriter; Path, Content: string;

  function ParseVariant(const Text: string): TJSONObject;
  var Builder: TPasSyntaxTreeBuilder; Stream: TStringStream; Root: TSyntaxNode;
    Sources: TObjectDictionary<string,TStringList>; Snapshots: TDictionary<string,string>;
    Clock: TStopwatch; Stack: TStack<TSyntaxNode>; Node: TSyntaxNode; Count: Integer;
  begin
    Result := TJSONObject.Create; Root := nil;
    Sources := TObjectDictionary<string,TStringList>.Create([doOwnsValues]);
    Snapshots := TDictionary<string,string>.Create;
    Builder := TPasSyntaxTreeBuilder.Create;
    Stream := TStringStream.Create(Text, TEncoding.UTF8);
    Clock := TStopwatch.StartNew;
    try
      Builder.InitDefinesDefinedByCompiler;
      Builder.IncludeHandler := TIncludeHandler.Create(Path, Sources, nil, Snapshots);
      try
        Root := Builder.Run(Stream, Path);
        Result.AddPair('success', TJSONBool.Create(Builder.Lexer.Lexer.TokenID = ptNull));
        Result.AddPair('eof', TJSONBool.Create(Builder.Lexer.Lexer.TokenID = ptNull));
        Count := 0; Stack := TStack<TSyntaxNode>.Create;
        try
          Stack.Push(Root);
          while Stack.Count > 0 do
          begin
            Node := Stack.Pop; Inc(Count);
            for var Child in Node.ChildNodes do Stack.Push(Child);
          end;
        finally Stack.Free; end;
        Result.AddPair('nodes', TJSONNumber.Create(Count));
      except
        on E: Exception do
        begin
          Result.AddPair('success', TJSONBool.Create(False));
          Result.AddPair('exception', E.ClassName);
          Result.AddPair('error', E.Message);
          if E is EParserException then
          begin
            Result.AddPair('errorFile', EParserException(E).FileName);
            Result.AddPair('line', TJSONNumber.Create(EParserException(E).Line));
            Result.AddPair('column', TJSONNumber.Create(EParserException(E).Col));
          end;
        end;
      end;
    finally
      Root.Free; Stream.Free;
      try Builder.Free;
      except on E: Exception do Result.AddPair('cleanupError', E.ClassName + ': ' + E.Message); end;
      Snapshots.Free; Sources.Free;
    end;
    Result.AddPair('seconds', TJSONNumber.Create(Clock.ElapsedTicks / TStopwatch.Frequency));
  end;

begin
  Files := TStringList.Create;
  Writer := OpenDiagnosticReport(OutputFile);
  try
    Writer.AutoFlush := True;
    Files.LoadFromFile(Manifest, TEncoding.UTF8);
    for Path in Files do
    begin
      Content := ReadSourceFile(Path);
      var Entry := TJSONObject.Create;
      try
        Entry.AddPair('file', Path);
        Entry.AddPair('raw', ParseVariant(Content));
        Entry.AddPair('interface', ParseVariant('unit __triage; interface ' + Content + ' implementation end.'));
        Entry.AddPair('implementation', ParseVariant('unit __triage; interface implementation ' + Content + ' end.'));
        Entry.AddPair('program', ParseVariant('program __triage; ' + Content));
        Entry.AddPair('declarations', ParseVariant('program __triage; ' + Content + ' begin end.'));
        Entry.AddPair('statements', ParseVariant('program __triage; begin ' + Content + ' end.'));
        Entry.AddPair('class', ParseVariant('unit __triage; interface type T__triage=class ' + Content + ' end; implementation end.'));
        Entry.AddPair('record', ParseVariant('unit __triage; interface type T__triage=record ' + Content + ' end; implementation end.'));
        Entry.AddPair('expression', ParseVariant('program __triage; var __value:Integer; begin __value:=' + Content + '; end.'));
        Entry.AddPair('array', ParseVariant('unit __triage; interface const __value:array[0..0] of Integer=(' + Content + '); implementation end.'));
        Entry.AddPair('type', ParseVariant('unit __triage; interface type T__triage=' + Content + '; implementation end.'));
        Writer.WriteLine(Entry.ToJSON);
      finally Entry.Free; end;
    end;
  finally Writer.Free; Files.Free; end;
end;

procedure AuditChunkTransfer(const OutputFile: string);
const Size = 100000;
var Source, Destination: TCodeChunkList; Clock: TStopwatch;
  Timings: TJSONObject; BeforeTicks, AfterTicks: Int64;
begin
  Source := TCodeChunkList.Create; Destination := TCodeChunkList.Create;
  Timings := TJSONObject.Create;
  try
    BeforeTicks := 0; AfterTicks := 0;
    for var Pass := 0 to 5 do
    begin
      Destination.Add(TCodeChunk.Create);
      Destination.Last.Name := 'existing';
      for var I := 0 to Size - 1 do
      begin
        var Chunk := TCodeChunk.Create;
        Chunk.StartLine := I;
        Source.Add(Chunk);
      end;
      Clock := TStopwatch.StartNew;
      if Odd(Pass) then Source.MoveTo(Destination)
      else while Source.Count > 0 do Destination.Add(Source.Extract(Source[0]));
      Clock.Stop;
      if Odd(Pass) then Inc(AfterTicks, Clock.ElapsedTicks)
      else Inc(BeforeTicks, Clock.ElapsedTicks);
      if (Source.Count <> 0) or (Destination.Count <> Size + 1) or
         (Destination[0].Name <> 'existing') then
        raise Exception.Create('Chunk transfer lost inputs');
      for var I := 0 to Size - 1 do
        if Destination[I+1].StartLine <> I then
          raise Exception.Create('Chunk transfer changed order');
      // Source destruction must not destroy the destination-owned records.
      Source.Free; Source := TCodeChunkList.Create;
      Destination.Clear;
    end;
    Source.MoveTo(Destination); // Empty list.
    try
      Source.MoveTo(Source);
      raise Exception.Create('Self transfer was accepted');
    except on E: EArgumentException do ; end;
    Timings.AddPair('recordsPerPass', TJSONNumber.Create(Size));
    Timings.AddPair('passesPerMethod', TJSONNumber.Create(3));
    Timings.AddPair('beforeSeconds', TJSONNumber.Create(BeforeTicks / TStopwatch.Frequency));
    Timings.AddPair('afterSeconds', TJSONNumber.Create(AfterTicks / TStopwatch.Frequency));
    TFile.WriteAllText(OutputFile, Timings.ToJSON, TEncoding.UTF8);
  finally Timings.Free; Destination.Free; Source.Free; end;
end;

procedure AuditParallelPaths(const Root, OutputFile: string);
var Scanner: TParallelFolderScanner; Paths: TStringList;
begin
  SetScanExcludedSources(ParamStr(4) = '--all-sources');
  if ParamStr(5) <> '' then SetSourceExtensions(ParamStr(5));
  Scanner := TParallelFolderScanner.Create;
  try
    Paths := Scanner.ScanFolderPathsOnly(Root);
    try Paths.SaveToFile(OutputFile, TEncoding.UTF8);
    finally Paths.Free; end;
  finally Scanner.Free; end;
end;

procedure AuditWriterBatches(const Manifest, OutputFile: string);
var Files: TStringList; Processor: TASTProcessor; Builder: TDatabaseBuilder;
  Parsed: TParsedFile; Chunks: TCodeChunkList; Embeddings: TEmbeddingList;
  Count: Integer; Path: string;
begin
  Files := TStringList.Create; Processor := TASTProcessor.Create;
  Builder := TDatabaseBuilder.Create; Embeddings := TEmbeddingList.Create;
  try
    Files.LoadFromFile(Manifest,TEncoding.UTF8); Count:=0;
    Builder.InitializeForHybrid(ChangeFileExt(OutputFile,'.db'),'','',0,'code','user','','');
    for var I:=Files.Count-1 downto 0 do
    begin
      Path:=Files[I]; Parsed:=TParsedFile.Create(Path,ReadSourceFile(Path));
      try
        Chunks:=Processor.ProcessSingleFile(Parsed);
        try
          Inc(Count,Chunks.Count); Builder.InsertChunkBatch(Chunks,Embeddings);
          // Exercise consecutive commits without a file-hash query resetting
          // the control command between prepared symbol/FTS writes.
          Builder.CommitAndContinue;
        finally Chunks.Free; end;
      finally Parsed.Free; end;
    end;
    TFile.WriteAllText(OutputFile,IntToStr(Count),TEncoding.UTF8);
  finally Embeddings.Free; Builder.Free; Processor.Free; Files.Free; end;
end;

procedure AuditBatch(const Manifest, OutputFile: string);
var Files, ParsedFiles: TStringList; Processor: TASTProcessor;
  Chunks: TCodeChunkList; Counts: TJSONArray; Path: string;
begin
  Files := TStringList.Create;
  ParsedFiles := TStringList.Create;
  Counts := TJSONArray.Create;
  Processor := TASTProcessor.Create;
  try
    Files.LoadFromFile(Manifest, TEncoding.UTF8);
    for Path in Files do ParsedFiles.AddObject(Path, TParsedFile.Create(Path, ReadSourceFile(Path)));
    for var Pass := 1 to 2 do
    begin
      Chunks := Processor.ProcessFiles(ParsedFiles);
      try Counts.AddElement(TJSONNumber.Create(Chunks.Count));
      finally Chunks.Free; end;
    end;
    TFile.WriteAllText(OutputFile, Counts.ToJSON, TEncoding.UTF8);
  finally
    Processor.Free;
    Counts.Free;
    for var I := 0 to ParsedFiles.Count-1 do ParsedFiles.Objects[I].Free;
    ParsedFiles.Free;
    Files.Free;
  end;
end;

var
  Files, Lines, InterfaceLines: TStringList;
  Processor: TASTProcessor;
  Parsed: TParsedFile;
  Chunks: TCodeChunkList;
  Report, Names: TJSONArray;
  Entry, Symbol: TJSONObject;
  Path, Content, Mode: string;
  I, J, K: Integer;
begin
  if ParamStr(3)='--variants' then
  begin AuditVariants(ParamStr(1),ParamStr(2)); Exit; end;
  if ParamStr(3)='--diagnostics' then
  begin
    if ParamCount=3 then AuditDiagnostics(ParamStr(1),ParamStr(2),'')
    else if (ParamCount=5) and (ParamStr(4)='--index-context') then
      AuditDiagnostics(ParamStr(1),ParamStr(2),ParamStr(5))
    else raise EArgumentException.Create('Usage: ASTCoverage manifest report --diagnostics [--index-context context.json]');
    Exit;
  end;
  if ParamStr(3)='--chunk-transfer' then
  begin AuditChunkTransfer(ParamStr(2)); Exit; end;
  if ParamStr(3)='--scan-paths' then
  begin AuditParallelPaths(ParamStr(1),ParamStr(2)); Exit; end;
  if ParamStr(3)='--write-batches' then
  begin AuditWriterBatches(ParamStr(1),ParamStr(2)); Exit; end;
  if ParamStr(3)='--batch' then
  begin AuditBatch(ParamStr(1),ParamStr(2)); Exit; end;
  Report := TJSONArray.Create;
  Files := TStringList.Create;
  Lines := TStringList.Create;
  InterfaceLines := TStringList.Create;
  Processor := TASTProcessor.Create;
  try
    Files.LoadFromFile(ParamStr(1), TEncoding.UTF8);
    for Path in Files do
    begin
      Lines.LoadFromFile(Path);
      InterfaceLines.Assign(Lines);
      for I := 0 to InterfaceLines.Count - 1 do
        if SameText(Trim(InterfaceLines[I]), 'implementation') then
        begin
          while InterfaceLines.Count > I + 1 do
            InterfaceLines.Delete(I + 1);
          InterfaceLines.Add('end.');
          Break;
        end;
      Entry := TJSONObject.Create;
      Entry.AddPair('file', Path);
      Report.AddElement(Entry);
      for J := 0 to 1 do
      begin
        if J = 0 then
        begin
          Mode := 'interface';
          Content := InterfaceLines.Text;
        end
        else
        begin
          Mode := 'full';
          Content := ReadSourceFile(Path);
        end;
        Parsed := TParsedFile.Create(Path, Content);
        try
          Chunks := Processor.ProcessSingleFile(Parsed);
          try
            Entry.AddPair(Mode + '_count', TJSONNumber.Create(Chunks.Count));
            Entry.AddPair(Mode + '_error', Processor.LastParseError);
            Entry.AddPair(Mode + '_mode', Processor.LastParseMode);
            Entry.AddPair(Mode + '_attempts', TJSONNumber.Create(Processor.LastParseAttempts));
            Entry.AddPair(Mode + '_original_error', Processor.LastFullParseError);
            Names := TJSONArray.Create;
            Entry.AddPair(Mode + '_symbols', Names);
            for K := 0 to Chunks.Count - 1 do
            begin
              Symbol := TJSONObject.Create;
              Symbol.AddPair('name', Chunks[K].Name);
              Symbol.AddPair('file', Chunks[K].FileName);
              Symbol.AddPair('kind', TJSONNumber.Create(Ord(Chunks[K].ChunkType)));
              Symbol.AddPair('line', TJSONNumber.Create(Chunks[K].StartLine));
              Symbol.AddPair('content', Chunks[K].Content);
              if Chunks[K].SourceSpansJSON<>'' then Symbol.AddPair('sourceSpans',TJSONObject.ParseJSONValue(Chunks[K].SourceSpansJSON));
              if Chunks[K].SelectionSpanJSON<>'' then Symbol.AddPair('selectionSpan',TJSONObject.ParseJSONValue(Chunks[K].SelectionSpanJSON));
              Symbol.AddPair('declaration', TJSONBool.Create(Chunks[K].IsDeclaration));
              Names.AddElement(Symbol);
            end;
          finally
            Chunks.Free;
          end;
        finally
          Parsed.Free;
        end;
      end;
    end;
    TFile.WriteAllText(ParamStr(2), Report.ToJSON, TEncoding.UTF8);
  finally
    Processor.Free;
    InterfaceLines.Free;
    Lines.Free;
    Files.Free;
    Report.Free;
  end;
end.
