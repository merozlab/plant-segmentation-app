/**
 * @generated SignedSource<<4afdb2a70748c957d8c7855d015566c6>>
 * @lightSyntaxTransform
 * @nogrep
 */

/* tslint:disable */
/* eslint-disable */
// @ts-nocheck

import { ConcreteRequest, Mutation } from 'relay-runtime';
export type CancelPropagateInVideoInput = {
  sessionId: string;
};
export type SAM3ModelCancelPropagateInVideoMutation$variables = {
  input: CancelPropagateInVideoInput;
};
export type SAM3ModelCancelPropagateInVideoMutation$data = {
  readonly cancelPropagateInVideo: {
    readonly success: boolean;
  };
};
export type SAM3ModelCancelPropagateInVideoMutation = {
  response: SAM3ModelCancelPropagateInVideoMutation$data;
  variables: SAM3ModelCancelPropagateInVideoMutation$variables;
};

const node: ConcreteRequest = (function(){
var v0 = [
  {
    "defaultValue": null,
    "kind": "LocalArgument",
    "name": "input"
  }
],
v1 = [
  {
    "alias": null,
    "args": [
      {
        "kind": "Variable",
        "name": "input",
        "variableName": "input"
      }
    ],
    "concreteType": "CancelPropagateInVideo",
    "kind": "LinkedField",
    "name": "cancelPropagateInVideo",
    "plural": false,
    "selections": [
      {
        "alias": null,
        "args": null,
        "kind": "ScalarField",
        "name": "success",
        "storageKey": null
      }
    ],
    "storageKey": null
  }
];
return {
  "fragment": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Fragment",
    "metadata": null,
    "name": "SAM3ModelCancelPropagateInVideoMutation",
    "selections": (v1/*: any*/),
    "type": "Mutation",
    "abstractKey": null
  },
  "kind": "Request",
  "operation": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Operation",
    "name": "SAM3ModelCancelPropagateInVideoMutation",
    "selections": (v1/*: any*/)
  },
  "params": {
    "cacheID": "9e66606b803024d97bfea6088d4ec741",
    "id": null,
    "metadata": {},
    "name": "SAM3ModelCancelPropagateInVideoMutation",
    "operationKind": "mutation",
    "text": "mutation SAM3ModelCancelPropagateInVideoMutation(\n  $input: CancelPropagateInVideoInput!\n) {\n  cancelPropagateInVideo(input: $input) {\n    success\n  }\n}\n"
  }
};
})();

(node as any).hash = "f6a0beaca1c6a13adb35d71cfa1a348a";

export default node;
