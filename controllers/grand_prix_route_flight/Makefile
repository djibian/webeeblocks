# Same Runtime, broker, Qt support and LAND/RESET composition, isolated output.
# Only the Windows production route selects the OS-backed epoch producer.
GP_DEADLINE_SOURCE = ../grand_prix_u_flight/grand_prix_u_deadline.cpp
GP_PREPARE_SCRIPT = ../../tools/grand_prix/prepare_route_runtime.py
GP_PREPARE_DEPENDENCIES = ../../tools/grand_prix/route_broker_outcome_v2.py
GP_EXTRA_CFLAGS = -DWEBEEBLOCKS_GP_ROUTE_MODE -I../grand_prix_u_flight
ifeq ($(OS),Windows_NT)
GP_EXTRA_CFLAGS += -DWEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG
DYNAMIC_LIBRARIES += -lbcrypt
endif
include ../grand_prix_u_flight/Makefile
