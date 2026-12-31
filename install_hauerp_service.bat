@echo off
title CCS HAU ERP - Permanent IIS Service Installer
echo Requesting Administrator privileges to install HAUERP Windows Service...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"d:\hau_erp\install_hauerp_service.ps1\"'"
