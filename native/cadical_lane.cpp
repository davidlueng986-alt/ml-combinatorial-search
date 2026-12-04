#include "cadical.hpp"
#include "tracer.hpp"

#include <climits>
#include <csignal>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <fcntl.h>
#include <unistd.h>

namespace {

class Origins final : public CaDiCaL::Tracer {
    std::ofstream out;
    bool solving = false;

public:
    explicit Origins(const std::string &path) : out(path) {
        if (!out) throw std::runtime_error("cannot open origin log");
    }

    void solve_query() override { solving = true; }

    void add_original_clause(int64_t id, bool, const std::vector<int> &clause,
                             bool restored) override {
        if (!solving || restored) return;
        out << id;
        for (int lit : clause) out << ' ' << lit;
        out << " 0\n";
    }
};

class Channel final : public CaDiCaL::ExternalPropagator, public CaDiCaL::Learner {
    const int limit;
    const int width = 12;
    std::string input;
    std::vector<int> current, learned;
    size_t cursor = 0;
    unsigned ticks = 0;

public:
    unsigned received = 0, traces = 0, dropped = 0;
    explicit Channel(int variables) : limit(variables) {
        for (int fd : {STDOUT_FILENO, STDIN_FILENO}) {
            int flags = fcntl(fd, F_GETFL);
            if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0)
                throw std::runtime_error("cannot set nonblocking solver pipes");
        }
    }

    void notify_assignment(const std::vector<int> &) override {}
    void notify_new_decision_level() override {}
    void notify_backtrack(size_t) override {}
    bool cb_check_found_model(const std::vector<int> &) override { return true; }

    bool learning(int size) override {
        return size > 0 && size <= width;
    }

    void learn(int lit) override {
        if (lit) {
            learned.push_back(lit);
            return;
        }
        std::string line;
        for (int term : learned) line += std::to_string(term) + ' ';
        line += "0\n";
        if (write(STDOUT_FILENO, line.data(), line.size()) == static_cast<ssize_t>(line.size()))
            ++traces;
        else
            ++dropped;
        learned.clear();
    }

    bool cb_has_external_clause(bool &forgettable) override {
        forgettable = false;
        if (input.find('\n') == std::string::npos) {
            if ((++ticks & 63u) != 1) return false;
            char bytes[4096];
            ssize_t size = read(STDIN_FILENO, bytes, sizeof(bytes));
            if (size <= 0) return false;
            input.append(bytes, static_cast<size_t>(size));
        }
        auto end = input.find('\n');
        if (end == std::string::npos) {
            if (input.size() > 4096) throw std::runtime_error("invalid lemma pipe frame");
            return false;
        }
        std::istringstream line(input.substr(0, end));
        input.erase(0, end + 1);
        current.clear();
        cursor = 0;
        int lit = 0;
        while (line >> lit && lit) {
            if (lit == INT_MIN || std::abs(lit) > limit)
                throw std::runtime_error("external literal outside the original CNF");
            current.push_back(lit);
        }
        if (!line || lit != 0 || (line >> lit)) throw std::runtime_error("invalid lemma pipe frame");
        ++received;
        return true;
    }

    int cb_add_external_clause_lit() override {
        return cursor < current.size() ? current[cursor++] : 0;
    }
};

} // namespace

int main(int argc, char **argv) try {
    if (argc != 5) {
        std::cerr << "usage: cadical-lane <cnf> <output-dir> <seed> <classic|trace>\n";
        return 2;
    }
    const std::string dir = argv[2], mode = argv[4];
    if (mode != "classic" && mode != "trace") return 2;
    std::signal(SIGPIPE, SIG_IGN);
    Origins origins(dir + "/origins.txt");
    CaDiCaL::Solver solver;
    solver.set("quiet", 1);
    solver.set("seed", std::stoi(argv[3]));
    solver.set("lrat", 1);
    solver.set("binary", 0);
    if (mode == "trace") solver.connect_proof_tracer(&origins, false);
    if (!solver.trace_proof((dir + "/solver.lrat").c_str()))
        throw std::runtime_error("cannot open proof log");
    int variables;
    if (const char *err = solver.read_dimacs(argv[1], variables))
        throw std::runtime_error(err);

    auto save = [&](int status, const Channel *channel) {
        solver.close_proof_trace(false);
        std::ofstream out(dir + "/answer.txt");
        if (!out) throw std::runtime_error("cannot open answer");
        out << status << '\n';
        if (status == 10) {
            for (int v = 1; v <= variables; ++v) out << solver.val(v) << ' ';
            out << '\n';
        }
        if (channel) out << channel->received << ' ' << channel->traces << ' ' << channel->dropped << '\n';
        if (!out) throw std::runtime_error("cannot write answer");
    };

    if (mode == "classic") {
        save(solver.solve(), nullptr);
    } else {
        Channel channel(variables);
        solver.connect_learner(&channel);
        solver.connect_external_propagator(&channel);
        for (int v = 1; v <= variables; ++v) solver.add_observed_var(v);
        save(solver.solve(), &channel);
        solver.disconnect_external_propagator();
        solver.disconnect_learner();
        solver.disconnect_proof_tracer(&origins);
    }
    return 0;
} catch (const std::exception &err) {
    std::cerr << err.what() << '\n';
    return 1;
}
