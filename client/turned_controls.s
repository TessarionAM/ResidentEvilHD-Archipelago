.intel_syntax noprefix
.set LEFTC, 0x11111111
.set MODE, 0x22222222
pad:
 pushad
 cmp dword ptr [LEFTC], 0
 je 9f
 dec dword ptr [LEFTC]
 lea esi, [ebx+0xcfc]
 mov ebp, 4
1: call turn
 add esi, 0x2c
 dec ebp
 jnz 1b
 call turn
9: popad
 pop eax
 cmp dword ptr [edi], 0
 pop edi
 pop esi
 pop ebx
 jmp eax
turn:
 test byte ptr [MODE], 1
 je 2f
 mov edx, 0x00220020
 lea edi, [esi+0x18]
 call swap
2: test byte ptr [MODE], 2
 je 3f
 mov edx, 0x00110010
 lea edi, [esi+0x1c]
 call swap
3: ret
swap:
 neg dword ptr [edi]
 neg dword ptr [edi+8]
 push 5
 pop ecx
4: mov eax, [esi+ecx*4]
 mov edi, eax
 shr edi, 2
 xor edi, eax
 and edi, edx
 xor eax, edi
 shl edi, 2
 xor eax, edi
 mov [esi+ecx*4], eax
 dec ecx
 jns 4b
 ret
.align 16
key:
 pushad
 cmp dword ptr [LEFTC], 0
 je 9f
 test byte ptr [MODE], 1
 je 2f
 mov eax, [edi+0xa48]
 mov edx, [edi+0xa4c]
 mov ecx, 0x25
 mov esi, 0x27
 call pair
2: test byte ptr [MODE], 2
 je 9f
 mov eax, [edi+0xa40]
 mov edx, [edi+0xa44]
 mov ecx, 0x26
 mov esi, 0x28
 call pair
9: popad
 .byte 0xa1
 .long 0x33333333
 ret
pair:
 cmp eax, ecx
 je 5f
 cmp eax, esi
 je 5f
 cmp edx, ecx
 je 5f
 cmp edx, esi
 je 5f
 push eax
 push edx
 mov eax, ecx
 mov edx, esi
 call bits
 pop edx
 pop eax
5:
bits:
 cmp eax, 0xff
 ja 6f
 cmp edx, 0xff
 ja 6f
 xor ecx, ecx
 bt [ebx], eax
 adc ecx, 0
 bt [ebx], edx
 adc ecx, 0
 cmp ecx, 1
 jne 6f
 btc [ebx], eax
 btc [ebx], edx
6: ret
