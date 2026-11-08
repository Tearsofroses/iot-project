# Offline tests for the sensor node maths - no board needed.
CC ?= cc
CXX ?= c++
all: test
test_model: test_model.c ../include/gh_infer.h ../include/model_weights.h test_vectors.h
	$(CC) -std=c11 -O2 -Wall -o $@ test_model.c -lm
test_proto: test_proto.cpp ../include/decision.h ../../common/espnow_proto.h
	$(CXX) -std=c++17 -O2 -Wall -o $@ test_proto.cpp
test: test_model test_proto
	./test_model && ./test_proto
clean:
	rm -f test_model test_proto
.PHONY: all test clean
