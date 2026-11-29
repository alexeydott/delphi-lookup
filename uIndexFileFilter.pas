unit uIndexFileFilter;

interface

// Optional UTF-8 manifest of absolute source paths for a curated indexing run.
function OutsideIndexFileList(const AFilePath: string): Boolean;
function OutsideIndexFolderList(const AFolderPath: string): Boolean;

implementation

uses
  System.SysUtils, System.Classes, System.IOUtils
  {$IFDEF MSWINDOWS}, Winapi.Windows{$ENDIF};

var
  AllowedFiles: TStringList;
  AllowedFolders: TStringList;

function OutsideIndexFileList(const AFilePath: string): Boolean;
begin
  Result := Assigned(AllowedFiles) and
    (AllowedFiles.IndexOf(ExpandFileName(AFilePath)) < 0);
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
  {$ELSE}
  Attributes := TDirectory.GetAttributes(AFolderPath, False);
  Result := TFileAttribute.faSymLink in Attributes;
  {$ENDIF}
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
  LoadFileList;
finalization
  AllowedFiles.Free;
  AllowedFolders.Free;
end.
