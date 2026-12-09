/* Host-only opt-in KUL2 inbox object adapter. Not a module API.
 * Caller owns exclusive storage access and must establish consent and
 * normal flash/PTT guards before calling. No resident allocation.
 * All scratch/input buffers must be disjoint. SPDX-License-Identifier: MIT */
#ifndef K6_INBOX_STORE_H
#define K6_INBOX_STORE_H
#include "../user_store.h"
#include "k6_inbox_snapshot.h"
#define K6IS_FN static __attribute__((unused))
enum { K6IS_OK=0, K6IS_UNCHANGED=1, K6IS_ABSENT=2,
       K6IS_DENIED=-20, K6IS_COLLISION=-21, K6IS_INVALID=-22 };
/* Directory is reopened each time, including after failed commits.
 * A corrupt, foreign or future-version object is NEVER claimed.
 * Caller must not expose scratch on failure; it may contain private text. */
K6IS_FN int k6is_read(ku_dir_t *dir,const kl_flash_t *fl,
                      uint8_t scratch[K6NS_MAX_LEN],unsigned *len,
                      unsigned consent,unsigned exclusive) {
  uint32_t addr;
  unsigned n;
  int rc;
  if(consent!=1 || exclusive!=1)return K6IS_DENIED;
  if(!dir || !fl || !fl->read || !scratch || !len)return K6IS_INVALID;
  rc=ku_open(dir,fl);if(rc)return rc;
  rc=ku_lookup(dir,KU_OBJECT_INBOX,&addr,&n);
  if(rc==KL_EMPTY)return K6IS_ABSENT;
  if(rc)return rc;
  if(n>K6NS_MAX_LEN || n<K6NS_HEADER+4)return K6IS_COLLISION;
  if(fl->read(addr,scratch,n))return KL_IO;
  if(k6ns_validate(scratch,n)!=K6NS_OK)return K6IS_COLLISION;
  *len=n;
  return K6IS_OK;
}
/* Save only a fully validated FIN1 object. Skip byte-identical writes to
 * reduce wear. An occupied but invalid ID is a hard collision. */
K6IS_FN int k6is_save(ku_dir_t *dir,const kl_flash_t *fl,
                      const uint8_t *data,unsigned n,
                      uint8_t scratch[K6NS_MAX_LEN],
                      unsigned consent,unsigned exclusive) {
  unsigned old=0,i;
  int rc;
  if(consent!=1 || exclusive!=1)return K6IS_DENIED;
  if(!fl || !fl->prog || !fl->erase ||
     k6ns_validate(data,n)!=K6NS_OK)return K6IS_INVALID;
  rc=k6is_read(dir,fl,scratch,&old,consent,exclusive);
  if(rc!=K6IS_OK && rc!=K6IS_ABSENT)return rc;
  if(rc==K6IS_OK && old==n) {
    for(i=0;i<n && scratch[i]==data[i];i++){}
    if(i==n)return K6IS_UNCHANGED;
  }
  return ku_put(dir,fl,KU_OBJECT_INBOX,data,n);
}
/* Logical deletion only. NOR sectors may retain stale plaintext. */
K6IS_FN int k6is_remove(ku_dir_t *dir,const kl_flash_t *fl,
                        uint8_t scratch[K6NS_MAX_LEN],
                        unsigned consent,unsigned exclusive) {
  unsigned n=0;
  int rc;
  if(consent!=1 || exclusive!=1)return K6IS_DENIED;
  if(!fl || !fl->prog || !fl->erase)return K6IS_INVALID;
  rc=k6is_read(dir,fl,scratch,&n,consent,exclusive);
  if(rc!=K6IS_OK)return rc;
  return ku_remove(dir,fl,KU_OBJECT_INBOX);
}
#endif
