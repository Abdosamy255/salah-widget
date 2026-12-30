@echo off
rem Starts the widget from the source code, without building anything.
where pyw >nul 2>nul && (start "" pyw -3 "%~dp0salah_widget_app.pyw") || (start "" pythonw "%~dp0salah_widget_app.pyw")
