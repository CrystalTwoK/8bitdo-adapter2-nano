@ Cortex-M0, Thumb-1 only. scripts/assemble_patch.py places this at 0x01050000.
@ Every absolute address below belongs to the v1.10 image; see AGENTS.md before changing one.

@ Wraps the stock BTstack event handler (0x01044CE5). Records the address type and address of
@ each advertising report so the connect helpers can use the peer's real address type.
hook_evt:
  push {r4, r5, r6, r7, lr}
  push {r0, r1, r2, r3}
  cmp r0, #4
  bne .Levt_call
  ldrb r1, [r2]
  cmp r1, #0xe2
  bne .Levt_call
  ldr r4, .Llit_seen
  ldrb r5, [r2, #3]
  strb r5, [r4]
  movs r5, #0
@ The report carries the address little-endian; the stock code compares it reversed.
.Levt_addr:
  movs r6, #9
  subs r6, r6, r5
  ldrb r7, [r2, r6]
  adds r6, r5, #1
  strb r7, [r4, r6]
  adds r5, #1
  cmp r5, #6
  blo .Levt_addr
.Levt_call:
  pop {r0, r1, r2, r3}
  ldr r4, .Llit_orig_evt
  blx r4
  pop {r4, r5, r6, r7, pc}

@ Wraps the stock notification listener (0x0103D7C5): passes 0x001E (Series) and 0x0025 (Nano).
@ Pads the Nano's 15-byte report to 16, since the parser reads byte 15 for Share and LT/RT bits.
hook_ntf:
  push {r4, r5, r6, r7, lr}
  push {r0, r1, r2, r3}
  cmp r0, #4
  bne .Lntf_call
  ldrb r0, [r2]
  cmp r0, #0xa7
  bne .Lntf_call
  ldrb r0, [r2, #5]
  cmp r0, #0
  bne .Lntf_drop
  ldrb r0, [r2, #4]
  cmp r0, #0x1e
  beq .Lntf_call
  cmp r0, #0x25
  bne .Lntf_drop
  ldrb r0, [r2, #7]
  cmp r0, #0
  bne .Lntf_call
  ldrb r0, [r2, #6]
  cmp r0, #15
  bne .Lntf_call
  ldr r3, [sp, #12]
  movs r0, #0
  strb r0, [r2, r3]
  adds r3, #1
  str r3, [sp, #12]
  movs r0, #16
  strb r0, [r2, #6]
  b .Lntf_call
.Lntf_drop:
  pop {r0, r1, r2, r3}
  pop {r4, r5, r6, r7, pc}
.Lntf_call:
  pop {r0, r1, r2, r3}
  ldr r4, .Llit_orig_ntf
  blx r4
  pop {r4, r5, r6, r7, pc}

@ Replaces "movs r0, #0x1e; b" in 0x01046960: BTstack only delivers notifications from handles
@ in the table that 0x0103B2D0 fills, so register both, then return through 0x01046960's epilogue.
xbox_handles:
  movs r0, #0x1e
  bl 0x0103b2d0
  movs r0, #0x25
  bl 0x0103b2d0
  pop {r4, r5, r6, pc}

@ In: r0 = 6-byte target address (reversed). Out: r1 = its address type, 0 (public) when the
@ address is neither the last advertiser nor the remembered random device. Keeps r0, r2-r7.
lookup_type:
  push {r2, r3, r4, r5, lr}
  ldr r4, .Llit_seen
  movs r5, #0
.Llk_last:
  ldrb r2, [r0, r5]
  adds r3, r5, #1
  ldrb r3, [r4, r3]
  cmp r2, r3
  bne .Llk_slot
  adds r5, #1
  cmp r5, #6
  blo .Llk_last
  ldrb r1, [r4]
  b .Llk_done
.Llk_slot:
  movs r5, #0
.Llk_slot_loop:
  ldrb r2, [r0, r5]
  movs r3, #9
  adds r3, r3, r5
  ldrb r3, [r4, r3]
  cmp r2, r3
  bne .Llk_none
  adds r5, #1
  cmp r5, #6
  blo .Llk_slot_loop
  ldrb r1, [r4, #8]
  b .Llk_done
.Llk_none:
  movs r1, #0
.Llk_done:
  cmp r1, #1
  bls .Llk_ret
  movs r1, #0
.Llk_ret:
  pop {r2, r3, r4, r5, pc}

@ The four fix_ helpers replace "movs r1, #0" (public address) before calls to 0x010494E0.
@ Pairing (0x010335C0): target at sp, r2 = 0. Remembers a random-address device for reconnects.
fix_pair:
  push {r0, r3, r4, r5, lr}
  add r0, sp, #20
  bl lookup_type
  cmp r1, #0
  beq .Lfp_out
  ldr r4, .Llit_seen
  strb r1, [r4, #8]
  movs r5, #0
.Lfp_copy:
  ldrb r3, [r0, r5]
  movs r2, #9
  adds r2, r2, r5
  strb r3, [r4, r2]
  adds r5, #1
  cmp r5, #6
  blo .Lfp_copy
.Lfp_out:
  movs r2, #0
  pop {r0, r3, r4, r5, pc}

@ 0x01033648: target at the caller's sp, r2 = 1.
fix_sp:
  push {r0, lr}
  add r0, sp, #8
  bl lookup_type
  movs r2, #1
  pop {r0, pc}

@ 0x01032490: target is the stored device at 0x20AE6, r2 = 1.
fix_stored:
  push {r0, lr}
  ldr r0, .Llit_stored
  bl lookup_type
  movs r2, #1
  pop {r0, pc}

@ 0x01031BF8: target in r5, r2 = 1.
fix_r5:
  push {r0, lr}
  mov r0, r5
  bl lookup_type
  movs r2, #1
  pop {r0, pc}

  .align 2
.Llit_orig_evt: .word 0x01044ce5
.Llit_orig_ntf: .word 0x0103d7c5
@ 15 bytes in the zero-initialised RAM that the ZI patch adds: +0 last advertiser type,
@ +1..6 its address, +8 remembered random device type, +9..14 its address.
.Llit_seen: .word 0x00026d28
.Llit_stored: .word 0x00020ae6
