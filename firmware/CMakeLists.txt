# Programme de l'horloge, pour ESP-IDF 5.5. La construction est decrite dans README.md.
cmake_minimum_required(VERSION 3.16)
set(COMPONENTS main)
file(STRINGS components/core/tables.cpp revision REGEX "REVISION\\[\\] = ")
string(REGEX REPLACE ".*\"(.*)\".*" "\\1" PROJECT_VER "${revision}")
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(qlocktwo)
