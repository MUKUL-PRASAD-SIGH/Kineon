#include <jni.h>
#include <stdlib.h>
#include <string.h>

#include "neurosense.h"

JNIEXPORT jbyteArray JNICALL
Java_com_kineon_tremortrack_NeuroSense_scoreJson(JNIEnv *env, jobject receiver, jbyteArray input) {
    (void) receiver;
    if (input == NULL) return NULL;

    jsize length = (*env)->GetArrayLength(env, input);
    char *json = malloc((size_t)length + 1);
    if (json == NULL) return NULL;
    (*env)->GetByteArrayRegion(env, input, 0, length, (jbyte *)json);
    if ((*env)->ExceptionCheck(env)) {
        free(json);
        return NULL;
    }
    json[length] = '\0';
    char *output = neurosense_score_json_v1(json);
    free(json);
    if (output == NULL) return NULL;

    jsize output_length = (jsize)strlen(output);
    jbyteArray result = (*env)->NewByteArray(env, output_length);
    if (result != NULL) {
        (*env)->SetByteArrayRegion(env, result, 0, output_length, (const jbyte *)output);
    }
    neurosense_free_json_v1(output);
    return result;
}
