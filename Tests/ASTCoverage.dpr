program ASTCoverage;

{$APPTYPE CONSOLE}

uses
  System.SysUtils, System.Classes, System.JSON, System.IOUtils,
  DelphiAST.Source,
  uASTProcessor in '..\uASTProcessor.pas',
  uFolderScanner in '..\uFolderScanner.pas',
  uIndexFileFilter in '..\uIndexFileFilter.pas';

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
