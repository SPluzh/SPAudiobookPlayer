/*
 * sp_rnnoise_bridge.c - Thin C bridge between BASS DSPPROC and librnnoise_ladspa.so
 *
 * Avoids Python GIL overhead/deadlocks in the real-time audio thread and
 * handles interleaved <-> planar float conversion for LADSPA mono/stereo plugins.
 */

#include <dlfcn.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Minimal LADSPA ABI definitions (ladspa.h v1.1 compatible) */
typedef float LADSPA_Data;
typedef int LADSPA_Properties;
typedef int LADSPA_PortDescriptor;
typedef int LADSPA_PortRangeHintDescriptor;
typedef void *LADSPA_Handle;

#define LADSPA_PORT_INPUT   0x1
#define LADSPA_PORT_OUTPUT  0x2
#define LADSPA_PORT_CONTROL 0x4
#define LADSPA_PORT_AUDIO   0x8

typedef struct _LADSPA_PortRangeHint {
    LADSPA_PortRangeHintDescriptor HintDescriptor;
    LADSPA_Data LowerBound;
    LADSPA_Data UpperBound;
} LADSPA_PortRangeHint;

typedef struct _LADSPA_Descriptor {
    unsigned long UniqueID;
    const char *Label;
    LADSPA_Properties Properties;
    const char *Name;
    const char *Maker;
    const char *Copyright;
    unsigned long PortCount;
    const LADSPA_PortDescriptor *PortDescriptors;
    const char *const *PortNames;
    const LADSPA_PortRangeHint *PortRangeHints;
    void *ImplementationData;
    LADSPA_Handle (*instantiate)(const struct _LADSPA_Descriptor *Descriptor,
                                 unsigned long SampleRate);
    void (*connect_port)(LADSPA_Handle Instance, unsigned long Port,
                         LADSPA_Data *DataLocation);
    void (*activate)(LADSPA_Handle Instance);
    void (*run)(LADSPA_Handle Instance, unsigned long SampleCount);
    void (*run_adding)(LADSPA_Handle Instance, unsigned long SampleCount);
    void (*set_run_adding_gain)(LADSPA_Handle Instance, LADSPA_Data Gain);
    void (*deactivate)(LADSPA_Handle Instance);
    void (*cleanup)(LADSPA_Handle Instance);
} LADSPA_Descriptor;

typedef const LADSPA_Descriptor *(*LADSPA_Descriptor_Function)(unsigned long Index);

#define SP_RNNOISE_CHUNK_FRAMES 4096

typedef struct {
    void *dl_handle;
    const LADSPA_Descriptor *desc;
    LADSPA_Handle instance;
    int channels;
    int plugin_channels; /* 1 for mono, 2 for stereo */
    int activated;

    /* Control port storage read by LADSPA plugin during run() */
    LADSPA_Data ctrl_vad_threshold;
    LADSPA_Data ctrl_vad_grace;
    LADSPA_Data ctrl_retro_grace;
    LADSPA_Data ctrl_dry_mix;
    LADSPA_Data ctrl_placeholder;
    LADSPA_Data ctrl_latency;
    LADSPA_Data ctrl_dummy;

    /* Lock-free atomic staging for UI thread -> audio thread updates */
    _Atomic float atomic_vad_threshold;
    _Atomic float atomic_vad_grace;
    _Atomic float atomic_retro_grace;
    _Atomic int reset_requested;

    /* Pre-allocated planar buffers (no malloc in audio callback) */
    float in_l[SP_RNNOISE_CHUNK_FRAMES];
    float in_r[SP_RNNOISE_CHUNK_FRAMES];
    float out_l[SP_RNNOISE_CHUNK_FRAMES];
    float out_r[SP_RNNOISE_CHUNK_FRAMES];
} sp_rnnoise_state_t;

static float clampf(float v, float lo, float hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static const LADSPA_Descriptor *find_descriptor(void *dl_handle, int want_stereo) {
    LADSPA_Descriptor_Function desc_fn =
        (LADSPA_Descriptor_Function)dlsym(dl_handle, "ladspa_descriptor");
    if (!desc_fn) {
        return NULL;
    }

    const char *target_label = want_stereo ? "noise_suppressor_stereo" : "noise_suppressor_mono";
    for (unsigned long i = 0;; ++i) {
        const LADSPA_Descriptor *d = desc_fn(i);
        if (!d) {
            break;
        }
        if (d->Label && strcmp(d->Label, target_label) == 0) {
            return d;
        }
    }
    return NULL;
}

void sp_rnnoise_destroy(void *state_ptr) {
    sp_rnnoise_state_t *st = (sp_rnnoise_state_t *)state_ptr;
    if (!st) {
        return;
    }

    if (st->instance && st->desc) {
        if (st->activated && st->desc->deactivate) {
            st->desc->deactivate(st->instance);
        }
        if (st->desc->cleanup) {
            st->desc->cleanup(st->instance);
        }
    }

    if (st->dl_handle) {
        dlclose(st->dl_handle);
    }

    free(st);
}

void *sp_rnnoise_create(const char *ladspa_path, int sample_rate, int channels) {
    if (!ladspa_path || sample_rate <= 0 || channels <= 0) {
        return NULL;
    }

    void *dl_handle = dlopen(ladspa_path, RTLD_NOW | RTLD_LOCAL);
    if (!dl_handle) {
        return NULL;
    }

    int want_stereo = (channels >= 2) ? 1 : 0;
    const LADSPA_Descriptor *desc = find_descriptor(dl_handle, want_stereo);
    if (!desc || !desc->instantiate || !desc->connect_port || !desc->run) {
        dlclose(dl_handle);
        return NULL;
    }

    sp_rnnoise_state_t *st = (sp_rnnoise_state_t *)calloc(1, sizeof(sp_rnnoise_state_t));
    if (!st) {
        dlclose(dl_handle);
        return NULL;
    }

    st->dl_handle = dl_handle;
    st->desc = desc;
    st->channels = channels;
    st->plugin_channels = want_stereo ? 2 : 1;

    /* Sensible defaults matching UI (90% threshold, 0ms grace, 0ms retro, 0.0 dry mix) */
    st->ctrl_vad_threshold = 89.1f;
    st->ctrl_vad_grace = 0.0f;
    st->ctrl_retro_grace = 0.0f;
    st->ctrl_dry_mix = 0.0f;
    st->ctrl_placeholder = 0.0f;
    st->ctrl_latency = 0.0f;
    st->ctrl_dummy = 0.0f;

    atomic_init(&st->atomic_vad_threshold, st->ctrl_vad_threshold);
    atomic_init(&st->atomic_vad_grace, st->ctrl_vad_grace);
    atomic_init(&st->atomic_retro_grace, st->ctrl_retro_grace);
    atomic_init(&st->reset_requested, 0);

    st->instance = desc->instantiate(desc, (unsigned long)sample_rate);
    if (!st->instance) {
        sp_rnnoise_destroy(st);
        return NULL;
    }

    /* Connect every port by descriptor/name so no port pointer is ever NULL */
    int audio_in_idx = 0;
    int audio_out_idx = 0;
    for (unsigned long p = 0; p < desc->PortCount; ++p) {
        LADSPA_PortDescriptor pd = desc->PortDescriptors[p];
        const char *pname = (desc->PortNames && desc->PortNames[p]) ? desc->PortNames[p] : "";

        if ((pd & LADSPA_PORT_AUDIO) && (pd & LADSPA_PORT_INPUT)) {
            LADSPA_Data *buf = (audio_in_idx == 0) ? st->in_l : st->in_r;
            desc->connect_port(st->instance, p, buf);
            audio_in_idx++;
        } else if ((pd & LADSPA_PORT_AUDIO) && (pd & LADSPA_PORT_OUTPUT)) {
            LADSPA_Data *buf = (audio_out_idx == 0) ? st->out_l : st->out_r;
            desc->connect_port(st->instance, p, buf);
            audio_out_idx++;
        } else if (strstr(pname, "Threshold") != NULL) {
            desc->connect_port(st->instance, p, &st->ctrl_vad_threshold);
        } else if (strstr(pname, "Retroactive") != NULL) {
            desc->connect_port(st->instance, p, &st->ctrl_retro_grace);
        } else if (strstr(pname, "Grace") != NULL) {
            desc->connect_port(st->instance, p, &st->ctrl_vad_grace);
        } else if (strstr(pname, "Dry Mix") != NULL) {
            desc->connect_port(st->instance, p, &st->ctrl_dry_mix);
        } else if (strstr(pname, "Placeholder") != NULL) {
            desc->connect_port(st->instance, p, &st->ctrl_placeholder);
        } else if (strstr(pname, "latency") != NULL) {
            desc->connect_port(st->instance, p, &st->ctrl_latency);
        } else {
            desc->connect_port(st->instance, p, &st->ctrl_dummy);
        }
    }

    if (desc->activate) {
        desc->activate(st->instance);
        st->activated = 1;
    }

    return st;
}

void sp_rnnoise_set_params(void *state_ptr, float vad_threshold, float vad_grace_period,
                           float vad_retroactive_grace) {
    sp_rnnoise_state_t *st = (sp_rnnoise_state_t *)state_ptr;
    if (!st) {
        return;
    }

    /* Map normalized 0.0..1.0 UI values to LADSPA port ranges */
    float thr = clampf(vad_threshold, 0.0f, 1.0f) * 99.0f;
    float grace = clampf(vad_grace_period, 0.0f, 1.0f) * 1000.0f;
    float retro = clampf(vad_retroactive_grace, 0.0f, 1.0f) * 200.0f;

    atomic_store_explicit(&st->atomic_vad_threshold, thr, memory_order_relaxed);
    atomic_store_explicit(&st->atomic_vad_grace, grace, memory_order_relaxed);
    atomic_store_explicit(&st->atomic_retro_grace, retro, memory_order_relaxed);
}

void sp_rnnoise_reset(void *state_ptr) {
    sp_rnnoise_state_t *st = (sp_rnnoise_state_t *)state_ptr;
    if (!st) {
        return;
    }
    atomic_store_explicit(&st->reset_requested, 1, memory_order_release);
}

void sp_rnnoise_dsp_proc(uint32_t handle, uint32_t channel, void *buffer,
                         uint32_t length, void *user) {
    (void)handle;
    (void)channel;

    sp_rnnoise_state_t *st = (sp_rnnoise_state_t *)user;
    if (!st || !st->instance || !st->desc || !buffer || length == 0) {
        return;
    }

    int channels = st->channels;
    if (channels <= 0) {
        return;
    }

    uint32_t total_floats = length / (uint32_t)sizeof(float);
    uint32_t total_frames = total_floats / (uint32_t)channels;
    if (total_frames == 0) {
        return;
    }

    /* Perform deferred reset on the audio thread so deactivate/activate never races with run() */
    if (atomic_exchange_explicit(&st->reset_requested, 0, memory_order_acq_rel)) {
        if (st->desc->deactivate && st->activated) {
            st->desc->deactivate(st->instance);
            st->activated = 0;
        }
        if (st->desc->activate) {
            st->desc->activate(st->instance);
            st->activated = 1;
        }
    }

    /* Pull latest control values lock-free */
    st->ctrl_vad_threshold = atomic_load_explicit(&st->atomic_vad_threshold, memory_order_relaxed);
    st->ctrl_vad_grace = atomic_load_explicit(&st->atomic_vad_grace, memory_order_relaxed);
    st->ctrl_retro_grace = atomic_load_explicit(&st->atomic_retro_grace, memory_order_relaxed);

    float *samples = (float *)buffer;
    uint32_t offset = 0;

    while (offset < total_frames) {
        uint32_t chunk = total_frames - offset;
        if (chunk > SP_RNNOISE_CHUNK_FRAMES) {
            chunk = SP_RNNOISE_CHUNK_FRAMES;
        }

        if (st->plugin_channels == 1) {
            for (uint32_t i = 0; i < chunk; ++i) {
                st->in_l[i] = samples[(offset + i) * (uint32_t)channels];
            }
            st->desc->run(st->instance, (unsigned long)chunk);
            for (uint32_t i = 0; i < chunk; ++i) {
                samples[(offset + i) * (uint32_t)channels] = st->out_l[i];
            }
        } else {
            for (uint32_t i = 0; i < chunk; ++i) {
                uint32_t base = (offset + i) * (uint32_t)channels;
                st->in_l[i] = samples[base];
                st->in_r[i] = samples[base + 1];
            }
            st->desc->run(st->instance, (unsigned long)chunk);
            for (uint32_t i = 0; i < chunk; ++i) {
                uint32_t base = (offset + i) * (uint32_t)channels;
                samples[base] = st->out_l[i];
                samples[base + 1] = st->out_r[i];
            }
        }

        offset += chunk;
    }
}
