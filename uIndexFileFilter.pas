unit uIndexFileFilter;

interface

// Optional UTF-8 manifest of absolute source paths for a curated indexing run.
function OutsideIndexFileList(const AFilePath: string): Boolean;
function OutsideIndexFolderList(const AFolderPath: string): Boolean;
procedure SetScanExcludedSources(AEnabled: Boolean);
function ScanExcludedSources: Boolean;
procedure SetSourceExtensions(const AExtensions: string);
function SourceExtensionsText: string;
function HasIndexFileList: Boolean;

implementation

uses
  System.SysUtils, System.Classes, System.IOUtils, System.RegularExpressions
  {$IFDEF MSWINDOWS}, Winapi.Windows{$ENDIF};

var
  AllowedFiles: TStringList;
  AllowedFolders: TStringList;
  IncludeExcludedSources: Boolean;
  SourceExtensions: TStringList;

procedure SetSourceExtensions(const AExtensions: string);
var Value, Extension: string; Selected: TStringList;
begin
  Selected := TStringList.Create;
  try
    Selected.Sorted := True;
    Selected.Duplicates := dupIgnore;
    for Value in AExtensions.Split([',', ';', '/']) do
    begin
      Extension := LowerCase(Trim(Value));
      if Extension.StartsWith('.') then Delete(Extension, 1, 1);
      if (Extension <> 'pas') and (Extension <> 'inc') and (Extension <> 'dpr') and
         (Extension <> 'dpk') and (Extension <> 'lpr') and (Extension <> 'pp') then
        raise EArgumentException.Create('Unsupported Pascal source extension: ' + Value);
      Selected.Add('.' + Extension);
    end;
    if Selected.Count = 0 then raise EArgumentException.Create('Source extensions are empty');
    FreeAndNil(SourceExtensions);
    SourceExtensions := Selected;
    Selected := nil;
  finally Selected.Free; end;
end;

function SourceExtensionsText: string;
begin
  Result := SourceExtensions.CommaText;
end;

function HasIndexFileList: Boolean;
begin
  Result := Assigned(AllowedFiles);
end;

function HiddenName(const APath: string): Boolean;
begin
  Result := ExtractFileName(ExcludeTrailingPathDelimiter(APath)).StartsWith('.');
end;

procedure SetScanExcludedSources(AEnabled: Boolean);
begin
  IncludeExcludedSources := AEnabled;
end;

function ScanExcludedSources: Boolean;
begin
  Result := IncludeExcludedSources;
end;

function OutsideIndexFileList(const AFilePath: string): Boolean;
{$IFDEF MSWINDOWS}var Attributes: DWORD;
{$ELSE}var Attributes: TFileAttributes;{$ENDIF}
begin
  if SourceExtensions.IndexOf(LowerCase(ExtractFileExt(AFilePath))) < 0 then Exit(True);
  Result := Assigned(AllowedFiles) and
    (AllowedFiles.IndexOf(ExpandFileName(AFilePath)) < 0);
  if Result then Exit;
  {$IFDEF MSWINDOWS}
  Attributes := GetFileAttributes(PChar(AFilePath));
  if Attributes = INVALID_FILE_ATTRIBUTES then RaiseLastOSError;
  Result := (Attributes and FILE_ATTRIBUTE_REPARSE_POINT) <> 0;
  if not IncludeExcludedSources then
    Result := Result or ((Attributes and FILE_ATTRIBUTE_HIDDEN) <> 0);
  {$ELSE}
  Attributes := TFile.GetAttributes(AFilePath, False);
  Result := TFileAttribute.faSymLink in Attributes;
  {$ENDIF}
  if not IncludeExcludedSources then
    Result := Result or HiddenName(AFilePath) or TRegEx.IsMatch(ExtractFileName(AFilePath),
      '(?i)(?:[._ -](?:bak|backup|old|orig|save|copy|копия)(?:[._ -]?\d+)?|\s*\(\d+\))\.(?:pas|inc|dpr|dpk|lpr|pp)$|^(?:copy of |копия |~)');
end;

function OutsideIndexFolderList(const AFolderPath: string): Boolean;
{$IFDEF MSWINDOWS}var Attributes: DWORD;
{$ELSE}var Attributes: TFileAttributes;{$ENDIF}
begin
  if Assigned(AllowedFolders) and
     (AllowedFolders.IndexOf(ExcludeTrailingPathDelimiter(ExpandFileName(AFolderPath))) < 0) then
    Exit(True);
  {$IFDEF MSWINDOWS}
  // IOUtils' Windows attribute conversion omits FILE_ATTRIBUTE_REPARSE_POINT.
  Attributes := GetFileAttributes(PChar(AFolderPath));
  if Attributes = INVALID_FILE_ATTRIBUTES then RaiseLastOSError;
  Result := (Attributes and FILE_ATTRIBUTE_REPARSE_POINT) <> 0;
  if not IncludeExcludedSources then
    Result := Result or ((Attributes and FILE_ATTRIBUTE_HIDDEN) <> 0);
  {$ELSE}
  Attributes := TDirectory.GetAttributes(AFolderPath, False);
  Result := TFileAttribute.faSymLink in Attributes;
  {$ENDIF}
  if not IncludeExcludedSources then Result := Result or HiddenName(AFolderPath);
end;

procedure LoadFileList;
var
  Manifest: string;
  Folder, Parent: string;
  I: Integer;
begin
  Manifest := GetEnvironmentVariable('DELPHI_LOOKUP_FILE_LIST');
  if Manifest = '' then
    Exit;
  AllowedFiles := TStringList.Create;
  AllowedFiles.CaseSensitive := False;
  AllowedFiles.LoadFromFile(Manifest, TEncoding.UTF8);
  for I := AllowedFiles.Count - 1 downto 0 do
    if Trim(AllowedFiles[I]) = '' then
      AllowedFiles.Delete(I)
    else
      AllowedFiles[I] := ExpandFileName(Trim(AllowedFiles[I]));
  AllowedFiles.Sorted := True;
  AllowedFolders := TStringList.Create;
  AllowedFolders.CaseSensitive := False;
  AllowedFolders.Sorted := True;
  AllowedFolders.Duplicates := dupIgnore;
  for I := 0 to AllowedFiles.Count - 1 do
  begin
    Folder := ExcludeTrailingPathDelimiter(ExtractFilePath(AllowedFiles[I]));
    while Folder <> '' do
    begin
      AllowedFolders.Add(Folder);
      Parent := ExcludeTrailingPathDelimiter(ExtractFilePath(Folder));
      if SameText(Parent, Folder) then Break;
      Folder := Parent;
    end;
  end;
end;

initialization
  SetSourceExtensions('pas');
  LoadFileList;
finalization
  SourceExtensions.Free;
  AllowedFiles.Free;
  AllowedFolders.Free;
end.
