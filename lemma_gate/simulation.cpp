// The test bench of lemma_gate/simulation.py. It is the same for every design: all inputs are one
// word, all outputs are one, and so are the assertions and the assume properties.
//
//   lemma_sim make <plan> <stimulus>           choose inputs that the design accepts
//   lemma_sim run <plan> <stimulus> <mutants>  run mutants on them, one line for each result
//
// A row of inputs is one cycle. The inputs are set, the logic settles, the checks are read, and then
// the clock rises. This is one step of the formal model.
#include "Vlemma.h"
#include "Vlemma___024root.h"
#include "verilated.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

using Row = std::array<uint32_t, LEMMA_IN>;
using Seen = std::array<uint32_t, LEMMA_OUT>;

// splitmix64. The standard library may choose other numbers on another platform.
struct Random {
    uint64_t state;
    uint64_t next() {
        uint64_t z = (state += 0x9e3779b97f4a7c15ull);
        z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ull;
        z = (z ^ (z >> 27)) * 0x94d049bb133111ebull;
        return z ^ (z >> 31);
    }
    uint32_t below(uint32_t n) { return static_cast<uint32_t>(next() >> 32) % n; }
    bool chance(uint32_t of_16) { return below(16) < of_16; }
};

enum Kind { DATA, RESET_LOW, RESET_HIGH, CLOCK, CONSTANT };
struct Field { int low, width, kind, group; };
struct Pattern { std::vector<std::pair<int, bool>> bits; };

struct Plan {
    std::vector<Field> fields;
    std::vector<Pattern> patterns;
    std::vector<std::pair<int, uint64_t>> constants;  // (width, value)
    std::vector<std::vector<Row>> traces;
    std::vector<uint32_t> graded;    // which assertions count
    std::vector<uint32_t> assumed;   // which assume properties have to hold
    std::vector<uint32_t> compared;  // which output bits are compared with the design
    std::vector<int> port_of;      // the output port of each output bit
    int episodes = 0, cycles = 0, groups = 0, settle = 1;
    int plain = 0;        // the first episodes, which use no trace
    bool clocks = false;  // is a clock an input like the others?
    uint64_t seed = 0;
};

static bool bit(const Row& row, int k) { return row[k / 32] >> (k % 32) & 1; }
static void put(Row& row, int k, bool value) {
    row[k / 32] = (row[k / 32] & ~(1u << (k % 32))) | (static_cast<uint32_t>(value) << (k % 32));
}

static bool rises(const Plan& plan, const Row& before, const Row& row) {
    for (const Field& f : plan.fields)
        if (f.kind == CLOCK && !bit(before, f.low) && bit(row, f.low)) return true;
    return false;
}

static Row from_hex(const std::string& text) {
    Row row{};
    int k = 0;
    for (auto at = text.rbegin(); at != text.rend(); ++at, k += 4) {
        const uint32_t digit = *at <= '9' ? *at - '0' : *at - 'a' + 10;
        if (k / 32 < LEMMA_IN) row[k / 32] |= digit << (k % 32);
    }
    return row;
}

static Plan read_plan(const char* path) {
    Plan plan;
    std::ifstream file(path);
    std::string line, word;
    while (std::getline(file, line)) {
        std::istringstream in(line);
        in >> word;
        if (word == "run") {
            in >> plan.episodes >> plan.cycles >> plan.seed >> plan.settle >> plan.plain;
        } else if (word == "field") {
            Field f{};
            in >> f.low >> f.width >> f.kind >> f.group;
            plan.groups = std::max(plan.groups, f.group + 1);
            plan.fields.push_back(f);
            plan.clocks = plan.clocks || f.kind == CLOCK;
        } else if (word == "pattern") {
            Pattern p;
            int k = 0, value = 0;
            while (in >> k >> value) p.bits.emplace_back(k, value != 0);
            plan.patterns.push_back(p);
        } else if (word == "constant") {
            std::pair<int, uint64_t> c;
            in >> c.first >> c.second;
            plan.constants.push_back(c);
        } else if (word == "trace") {
            plan.traces.emplace_back();
        } else if (word == "row") {
            in >> word;
            plan.traces.back().push_back(from_hex(word));
        } else if (word == "graded") {
            uint32_t value = 0;
            while (in >> value) plan.graded.push_back(value);
        } else if (word == "assumed" || word == "compared") {
            uint32_t value = 0;
            while (in >> value) (word == "assumed" ? plan.assumed : plan.compared).push_back(value);
        } else if (word == "ports") {
            int port = 0;
            while (in >> port) plan.port_of.push_back(port);
        }
    }
    return plan;
}

// Two copies of the model, one with every register at 0 when the power comes on, and one with random
// values. The formal model lets these registers have any value.
struct Bench {
    using Root = std::remove_reference_t<decltype(*std::declval<Vlemma>().rootp)>;
    std::array<VerilatedContext, 2> context;
    std::array<std::unique_ptr<Vlemma>, 2> model;
    std::array<std::vector<char>, 2> start;

    explicit Bench(uint64_t seed) {
        for (size_t k = 0; k < 2; ++k) {
            context[k].randReset(k ? 2 : 0);
            context[k].randSeed(static_cast<int>(seed % 2147483646) + 1);
            model[k] = std::make_unique<Vlemma>(&context[k]);
            model[k]->lemma_clk = 0;
            model[k]->eval();
            start[k].resize(sizeof(Root));
            std::memcpy(start[k].data(), static_cast<void*>(model[k]->rootp), sizeof(Root));
        }
    }
    // The whole state lies in one object and holds no memory of its own, so a copy of its bytes
    // brings it back. The control that runs the design again after the mutants checks this.
    Vlemma& load(size_t which) {
        std::memcpy(static_cast<void*>(model[which]->rootp), start[which].data(), sizeof(Root));
        return *model[which];
    }
};

static void settle(Vlemma& m, const Row& row) {
    for (int k = 0; k < LEMMA_IN; ++k) m.lemma_in[k] = row[k];
    m.lemma_clk = 0;
    m.eval();
}
static void rise(Vlemma& m) {
    m.lemma_clk = 1;
    m.eval();
}
static bool broken(const Vlemma& m, const Plan& plan) {
    uint32_t any = 0;
    for (int k = 0; k < LEMMA_ASSUMED; ++k) any |= m.lemma_broken[k] & plan.assumed[k];
    return any != 0;
}
static bool fails(const Vlemma& m, const std::vector<uint32_t>& graded) {
    uint32_t any = 0;
    for (int k = 0; k < LEMMA_ASSERTED; ++k) any |= m.lemma_fail[k] & graded[k];
    return any != 0;
}

// Chooses the inputs of one episode, one cycle after the other.
struct Driver {
    const Plan& plan;
    Random random;
    std::vector<int> density;  // how often a bit is 1, of 16
    std::vector<int> habit;    // what a wide field mostly gets
    int hold, reset_for, reset_again, clock_rate, use_pool, use_pattern;

    Driver(const Plan& p, int episode)
        : plan(p), random{p.seed * 1000003ull + static_cast<uint64_t>(episode)} {
        random.next();
        static const int densities[] = {1, 4, 8, 8, 12, 15, 16};
        for (size_t k = 0; k < plan.fields.size(); ++k) {
            density.push_back(densities[random.below(7)]);
            habit.push_back(static_cast<int>(random.below(8)));
        }
        static const int holds[] = {0, 0, 4, 8, 14};
        hold = holds[random.below(5)];
        reset_for = plan.settle + static_cast<int>(random.below(3));
        reset_again = random.below(3) == 0 ? 1 : 0;
        static const int rates[] = {8, 16, 4, 8};
        clock_rate = rates[random.below(4)];
        use_pool = static_cast<int>(random.below(4)) * 4;
        // What a solver chose can differ from release to release. The plain episodes do not.
        if (plan.traces.empty() || episode < plan.plain) use_pool = 0;
        use_pattern = plan.patterns.empty() ? 0 : static_cast<int>(random.below(3)) * 6;
    }

    const Row& any_row() {
        const auto& trace = plan.traces[random.below(static_cast<uint32_t>(plan.traces.size()))];
        return trace[random.below(static_cast<uint32_t>(trace.size()))];
    }

    void fill(Row& row, const Row& before, size_t index) {
        const Field& f = plan.fields[index];
        if (f.width == 1) {
            put(row, f.low, random.chance(density[index]));
            return;
        }
        const int mode = random.chance(8) ? habit[index] : static_cast<int>(random.below(8));
        uint64_t value = 0;
        bool known = true;
        if (mode == 1) {
            value = ~0ull;
        } else if (mode == 2) {
            value = random.next() & 15;
        } else if (mode == 3 && !plan.constants.empty()) {
            const auto& c = plan.constants[random.below(
                static_cast<uint32_t>(plan.constants.size()))];
            value = c.second ^ (random.chance(4) ? random.next() & 15 : 0);
        } else if (mode == 4) {
            for (int k = 0; k < std::min(f.width, 64); ++k)
                value |= static_cast<uint64_t>(bit(before, f.low + k)) << k;
            value += random.chance(8) ? 1 : 4;
        } else if (mode == 5) {
            value = 1ull << random.below(static_cast<uint32_t>(std::min(f.width, 64)));
        } else if (mode >= 6) {
            known = false;
        }
        for (int k = 0; k < f.width; ++k) {
            if (!known && k % 64 == 0) value = random.next();
            put(row, f.low + k, k < 64 || !known ? value >> (k % 64) & 1 : value >> 63 & 1);
        }
    }

    Row propose(const Row& before, int cycle, int attempt) {
        Row row = before;
        if (attempt < 60) {
            // Later attempts change less, because an assumption can tie many inputs together.
            const uint32_t part = attempt < 24 ? 16 : attempt < 40 ? 4 : 1;
            std::vector<int> how(static_cast<size_t>(plan.groups));
            Row pooled{};
            for (int& h : how) {
                h = random.below(16) >= part || random.chance(hold) ? 0 : random.chance(use_pool) ? 2 : 1;
            }
            if (use_pool) {
                pooled = any_row();
                if (random.chance(5)) {
                    // Check bits of a linear code stay right in the sum of three words.
                    const Row &a = any_row(), &b = any_row();
                    for (int k = 0; k < LEMMA_IN; ++k) pooled[k] ^= a[k] ^ b[k];
                }
            }
            for (size_t k = 0; k < plan.fields.size(); ++k) {
                const Field& f = plan.fields[k];
                if (f.kind != DATA || how[f.group] == 0) continue;
                if (how[f.group] == 1) {
                    fill(row, before, k);
                } else if (f.width > 1 || !random.chance(4)) {
                    for (int b = 0; b < f.width; ++b) put(row, f.low + b, bit(pooled, f.low + b));
                } else {
                    fill(row, before, k);
                }
            }
            if (random.chance(use_pattern)) {
                const auto& p = plan.patterns[random.below(
                    static_cast<uint32_t>(plan.patterns.size()))];
                for (const auto& [k, value] : p.bits) put(row, k, value);
            }
        }
        const bool together = !random.chance(2);
        bool active = cycle < reset_for || (reset_again && random.below(24) == 0);
        for (size_t k = 0; k < plan.fields.size(); ++k) {
            const Field& f = plan.fields[k];
            if (f.kind == RESET_LOW || f.kind == RESET_HIGH) {
                if (!together && cycle >= reset_for) active = reset_again && random.below(24) == 0;
                put(row, f.low, active == (f.kind == RESET_HIGH));
            } else if (f.kind == CLOCK) {
                put(row, f.low, bit(before, f.low) ^ random.chance(clock_rate));
            } else if (f.kind == CONSTANT && cycle == 0) {
                fill(row, before, k);
            }
        }
        return row;
    }
};

static int make(const Plan& plan, const char* target) {
    Bench bench(plan.seed);
    std::ofstream out(target, std::ios::binary);
    const auto word = [&](uint32_t w) { out.write(reinterpret_cast<const char*>(&w), 4); };
    word(static_cast<uint32_t>(plan.episodes));
    for (int e = 0; e < plan.episodes; ++e) {
        Vlemma& m = bench.load(static_cast<size_t>(e % 2));
        m.lemma_mutsel = 0;
        Driver driver(plan, e);
        const int t = e - plan.plain;
        const auto* trace =
            t >= 0 && t < static_cast<int>(plan.traces.size()) ? &plan.traces[t] : nullptr;
        const int longest = e % 8 == 7 ? 4 * plan.cycles : plan.cycles;
        std::vector<Row> rows;
        Row before{};
        for (int c = 0; c < longest; ++c) {
            bool found = false;
            Row row{};
            for (int attempt = 0; attempt < 64 && !found; ++attempt) {
                if (attempt == 0 && trace && c < static_cast<int>(trace->size())) {
                    row = (*trace)[c];
                } else {
                    row = driver.propose(before, c, attempt);
                }
                settle(m, row);
                found = !broken(m, plan);
            }
            if (!found) break;
            if (fails(m, plan.graded)) {
                std::printf("golden %d %d\n", e, c);
                return 0;
            }
            rows.push_back(row);
            before = row;
            rise(m);
        }
        word(static_cast<uint32_t>(rows.size()));
        for (const Row& row : rows) out.write(reinterpret_cast<const char*>(row.data()), 4 * LEMMA_IN);
    }
    std::printf("made %d\n", plan.episodes);
    return 0;
}

static int run(const Plan& plan, const char* stimulus, const char* list) {
    Bench bench(plan.seed);
    std::ifstream in(stimulus, std::ios::binary);
    const auto word = [&]() { uint32_t w = 0; in.read(reinterpret_cast<char*>(&w), 4); return w; };
    std::vector<std::vector<Row>> episodes(word());
    for (auto& rows : episodes) {
        rows.resize(word());
        for (Row& row : rows) in.read(reinterpret_cast<char*>(row.data()), 4 * LEMMA_IN);
    }
    std::vector<std::vector<Seen>> golden(episodes.size());
    uint64_t design = 0xcbf29ce484222325ull;  // FNV-1a over what the design shows
    for (size_t e = 0; e < episodes.size(); ++e) {
        Vlemma& m = bench.load(e % 2);
        m.lemma_mutsel = 0;
        for (const Row& row : episodes[e]) {
            settle(m, row);
            Seen seen;
            for (int k = 0; k < LEMMA_OUT; ++k) {
                seen[k] = m.lemma_out[k];
                design = (design ^ seen[k]) * 0x100000001b3ull;
            }
            golden[e].push_back(seen);
            rise(m);
        }
    }
    // Every process says what the design did. All of them have to say the same, whatever mutants are
    // in the model with it.
    std::printf("design %016llx\n", static_cast<unsigned long long>(design));
    std::ifstream mutants(list);
    uint32_t number = 0, until = 0;  // 0: the whole stimulus, 1: a kill, 2: the first difference
    while (mutants >> number >> until) {
        size_t shortest = ~size_t{0};
        for (size_t e = 0; e < episodes.size(); ++e) {
            Vlemma& m = bench.load(e % 2);
            m.lemma_mutsel = number;
            int killed = -1, differs = -1;
            bool valid = true;
            std::array<uint32_t, LEMMA_ASSERTED> by{};
            Seen changed{}, other{};
            for (size_t c = 0; c < episodes[e].size() && c < shortest; ++c) {
                // With several clocks, an output counts where a clock samples it: at a rising edge,
                // with the value of the step before. The miter compares there too.
                const bool sampled = c > 0 && rises(plan, episodes[e][c - 1], episodes[e][c]);
                // Every output is noted, but only a difference at a compared one is a witness.
                for (int k = 0; sampled && k < LEMMA_OUT; ++k) {
                    changed[k] |= other[k];
                    if (other[k] & plan.compared[k] && differs < 0) differs = static_cast<int>(c - 1);
                }
                settle(m, episodes[e][c]);
                for (int k = 0; k < LEMMA_OUT; ++k) {
                    other[k] = m.lemma_out[k] ^ golden[e][c][k];
                    if (plan.clocks) continue;
                    changed[k] |= other[k];
                    if (other[k] & plan.compared[k] && differs < 0) differs = static_cast<int>(c);
                }
                // A trace that breaks an assume property on the mutant kills nothing from there on.
                valid = valid && !broken(m, plan);
                if (valid && killed < 0 && fails(m, plan.graded)) {
                    killed = static_cast<int>(c);
                    for (int k = 0; k < LEMMA_ASSERTED; ++k) by[k] = m.lemma_fail[k] & plan.graded[k];
                    if (until == 1) break;
                }
                if (until == 2 && differs >= 0) break;
                rise(m);
            }
            const bool silent = std::all_of(changed.begin(), changed.end(), [](uint32_t w) { return !w; });
            if (killed < 0 && silent) continue;
            std::printf("%u %zu %d", number, e, killed);
            for (int k = 0; k < LEMMA_ASSERTED; ++k)
                for (int b = 0; b < 32; ++b)
                    if (by[k] >> b & 1) std::printf(" a%d", 32 * k + b);
            std::printf(" d%d", differs);
            int last = -1;
            for (size_t b = 0; b < plan.port_of.size(); ++b) {
                if ((changed[b / 32] >> (b % 32) & 1) && plan.port_of[b] != last) {
                    last = plan.port_of[b];
                    std::printf(" p%d", last);
                }
            }
            std::printf("\n");
            if (until == 1 && killed >= 0) break;
            if (until == 2 && differs >= 0) shortest = static_cast<size_t>(differs);
        }
    }
    std::printf("end\n");
    return 0;
}

int main(int argc, char** argv) {
    const std::string mode = argc > 1 ? argv[1] : "";
    if (mode == "make" && argc == 4) return make(read_plan(argv[2]), argv[3]);
    if (mode == "run" && argc == 5) return run(read_plan(argv[2]), argv[3], argv[4]);
    std::fprintf(stderr, "usage: lemma_sim make|run <plan> <stimulus> [<mutants>]\n");
    return 2;
}
