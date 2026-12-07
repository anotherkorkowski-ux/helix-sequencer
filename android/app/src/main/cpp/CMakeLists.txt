cmake_minimum_required(VERSION 3.22)
project(helix_offline_lyrics LANGUAGES C CXX)
include(FetchContent)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
# Same pinned runtime is used by the Android app and host verification CLI.
FetchContent_Declare(whisper
    GIT_REPOSITORY https://github.com/ggml-org/whisper.cpp.git
    GIT_TAG 4979e04f5dcaccb36057e059bbaed8a2f5288315
    GIT_PROGRESS TRUE)
FetchContent_MakeAvailable(whisper)
if(ANDROID)
    add_library(helix_lyrics SHARED local_lyrics.cpp)
    target_link_libraries(helix_lyrics PRIVATE whisper)
else()
    add_executable(helix_lyrics local_lyrics.cpp)
    target_link_libraries(helix_lyrics PRIVATE whisper)
endif()
target_compile_features(helix_lyrics PRIVATE cxx_std_17)
