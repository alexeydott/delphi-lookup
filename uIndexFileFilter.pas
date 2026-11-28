unit uIndexFileFilter;

interface

// Optional UTF-8 manifest of absolute source paths for a curated indexing run.
function OutsideIndexFileList(const AFilePath: string): Boolean;

implementation

uses
  System.SysUtils, System.Classes;

var
  AllowedFiles: TStringList;

function OutsideIndexFileList(const AFilePath: string): Boolean;
begin
  Result := Assigned(AllowedFiles) and
    (AllowedFiles.IndexOf(ExpandFileName(AFilePath)) < 0);
end;

procedure LoadFileList;
var
  Manifest: string;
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
end;

initialization
  LoadFileList;
finalization
  AllowedFiles.Free;
end.
