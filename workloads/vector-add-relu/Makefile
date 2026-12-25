NAME = program
SRCS = main.c kernel.c
MODE ?= test
INSTRUMENT ?= none
DST_DIR = $(CURDIR)/build/obj-$(MODE)-$(INSTRUMENT)
BINARY = $(CURDIR)/build/program-$(MODE)-$(INSTRUMENT)
INC_DIR += $(CURDIR)/.xsai-prof $(CURDIR)/build
MARCH = rv64gcv_zba_zbb_zbc_zbs
export MARCH
CFLAGS += -g -O2 -DXSAI_PROF_TRACE=$(if $(filter trace,$(INSTRUMENT)),1,0)
CFLAGS += -DXSAI_PROF_HPM=$(if $(filter hpm,$(INSTRUMENT)),1,0)
include $(AM_HOME)/Makefile.app
LINK_FILES += $(shell riscv64-linux-gnu-gcc -print-libgcc-file-name)
