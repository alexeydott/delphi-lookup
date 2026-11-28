unit uHybridLauncher;

interface

// Opt-in hybrid mode; the ordinary indexed LSP remains available without Python.
function LaunchHybrid: Boolean;

implementation

uses System.SysUtils, System.IOUtils, Winapi.Windows;

function QuoteArgument(const Value: string): string;
var
  C: Char;
  Slashes: Integer;
begin
  Result := '"';
  Slashes := 0;
  for C in Value do
    if C = '\' then
      Inc(Slashes)
    else
    begin
      if C = '"' then
        Result := Result + StringOfChar('\', Slashes * 2 + 1) + C
      else
        Result := Result + StringOfChar('\', Slashes) + C;
      Slashes := 0;
    end;
  Result := Result + StringOfChar('\', Slashes * 2) + '"';
end;

function LaunchHybrid: Boolean;
var
  I: Integer;
  Command, Python, Script: string;
  Startup: TStartupInfo;
  Process: TProcessInformation;
  Code: DWORD;
  Job: THandle;
  Limits: TJobObjectExtendedLimitInformation;
begin
  Result := False;
  for I := 1 to ParamCount do
    if ParamStr(I) = '--hybrid' then Result := True;
  if not Result then Exit;
  Python := GetEnvironmentVariable('DELPHI_LOOKUP_PYTHON');
  if Python = '' then Python := 'python.exe';
  Script := TPath.Combine(ExtractFilePath(ParamStr(0)), 'LSP\delphi_lsp.py');
  if not FileExists(Script) then
    raise Exception.Create('Hybrid LSP script missing: ' + Script);
  Command := QuoteArgument(Python) + ' -u ' + QuoteArgument(Script);
  for I := 1 to ParamCount do
    if ParamStr(I) <> '--hybrid' then
      Command := Command + ' ' + QuoteArgument(ParamStr(I));
  Startup := Default(TStartupInfo);
  Startup.cb := SizeOf(Startup);
  Startup.dwFlags := STARTF_USESTDHANDLES;
  Startup.hStdInput := GetStdHandle(STD_INPUT_HANDLE);
  Startup.hStdOutput := GetStdHandle(STD_OUTPUT_HANDLE);
  Startup.hStdError := GetStdHandle(STD_ERROR_HANDLE);
  UniqueString(Command);
  Job := CreateJobObject(nil, nil);
  if Job = 0 then RaiseLastOSError;
  Limits := Default(TJobObjectExtendedLimitInformation);
  Limits.BasicLimitInformation.LimitFlags := JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
  if not SetInformationJobObject(Job, JobObjectExtendedLimitInformation, @Limits, SizeOf(Limits)) then
  begin
    CloseHandle(Job);
    RaiseLastOSError;
  end;
  if not CreateProcess(nil, PChar(Command), nil, nil, True, CREATE_NO_WINDOW or CREATE_SUSPENDED,
    nil, nil, Startup, Process) then
  begin
    CloseHandle(Job);
    RaiseLastOSError;
  end;
  try
    if not AssignProcessToJobObject(Job, Process.hProcess) then
    begin
      TerminateProcess(Process.hProcess, 1);
      RaiseLastOSError;
    end;
    if ResumeThread(Process.hThread) = DWORD(-1) then RaiseLastOSError;
    if WaitForSingleObject(Process.hProcess, INFINITE) = WAIT_FAILED then RaiseLastOSError;
    if not GetExitCodeProcess(Process.hProcess, Code) then RaiseLastOSError;
    System.ExitCode := Code;
  finally
    CloseHandle(Process.hThread);
    CloseHandle(Process.hProcess);
    CloseHandle(Job);
  end;
end;

end.
